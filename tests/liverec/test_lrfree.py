"""LIVE REC free takes (2.7: liverec_eng.c, liverec_xml.c, liverec.h; bank 2) under Unicorn, on test_liverec.py's
rig (its head: the real slot setup / attach / sum, seqsrc_tick with LIVE REC's tick inside, the modelled sequencer and
transport, stock's REC press as its code acts, FZ + DN).

The owner's rules (26 Dec), each checked here and each failing on 2.6:
  - REC to REC: a take starts in the very block REC is seen pressed while playing (no arming, no loop wait), ends in the
    block REC is pressed again (or STOP, or + 0x144), and loops over exactly that span, from its start at once, without
    a seam (the end block plays position 0); its clock is real time (audio blocks: tempo changes leave it alone);
  - PLAY restarts every free take from its start (A) at once; with lre.sync 1 (B, switchable) from where its sequence
    was when the take began; stopped, the knob alone;
  - REC while stopped arms; the take starts exactly in the PLAY block; a tap of one block is never missed (every tap
    length 1..16 blocks, with the pick at any distance before it); the end press that turned stock's note recording on
    turns it off again (stock's own REC press, held byte put back);
  - the hand wins until the take's next start, with LR_GRACE (128 ms) after a commit or a restart in which a hand still
    settling does not mute it;
  - long takes: 22,500 blocks (60 s) of a change in every block kept whole and replayed bit for bit over a wrap; the arena
    taken when the take starts (the GUI's frame or the disk task's pass), never by the audio task; out of chunks the
    lanes' old takes give theirs up, then every lane ends in the same block with one stock REC press; no room for the
    arena: a take ends where a buffer fills; six lanes with old takes re-recorded in one take all get their new take;
  - a pasted copy of a long take plays in phase from its first block, its seek a binary search (cost ceiling, up to the
    full 24,960 events); a pad pasted after a commit with no PLAY in between plays the original's value in every block;
  - no event left out of a take that goes on: with no arena yet at the 385th event (neither the GUI nor the disk task ran
    since the take started) the take ends there, its 384 events whole, REC off;
  - a buffer pinned by a reader (the save, a paste's copy) is never recorded into: the pinned lane's hand moved meanwhile
    (its take there, or cleared) records into another buffer, the pinned one byte for byte as it was;
  - the clock slots' sequence pointers (backup SRAM, they outlive a restart) are followed only while the object they name
    says it is that cell's sequence: a stale one is read at its id word alone, by the take's clock, the take's start and
    the start aligned to the sequence; a table with no magic (random words after a power loss) is not followed at all;
  - a knob take's value on the knob: ccvis.c's heard value is the take's int, to the frame, for Start / Length / Loop
    Start / Loop End (any sample length up to 2^23 frames, any Amount) and Pitch;
  - save / load: a 24,960-event take streamed into the preset file (f_write, no heap, no name returned), read back
    event for event, saved again byte for byte; a take that fits xbuf as a 0x10 take's name; corrupt 0x20 names give an
    empty lane; the save pins the take's buffer (a commit meanwhile defers its chunks);
  - 2.6 takes (format 0x10, loops 1 / 2) load, replay (pass-start resume, 2-loop takes, tempo) and save as 2.6: against
    a model of 2.6's play() block for block, byte-identical save; their cost per block no dearer than 2.6's (ceilings
    measured on 2.6's build with this scenario);
  - the pick (lr_soft): a reservation only (no lane in use, no take armed), bound in the press block; another Source lets
    it go (nothing left); a waiting slot pasted onto another pad records there too; a pick while a take records joins it; 'No lane' with no room for the pool or no free lane;
    the press timing equals 2.6's lane-at-pick timing at every offset around a loop start (the first 2.7 build's GUI-frame
    arming missed it); a pick while a take is armed joins it.
NOT here: the screens (test_liverec_ui.py, test_srclist.py), the whole firmware's preset.xml (test_liverec_xml.py).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import base64
import os
import random
import struct

_src = open("tests/liverec/test_liverec.py").read()
exec(compile(_src[:_src.index("pad_reset()\nFP = PAD")], "test_liverec_head", "exec"))
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ   # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3   # noqa: E402

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


LR_SECS, FREE, START_NOW, GRACE = 17, 3, 0xFFFFFFFF, 48
PEND, PEND0, NOLANE = 0x207F, 0x20BF, 0x203F
CAP, CHUNK, CHUNKS = 384, 512, 48
TAKE_MAX = CAP + CHUNKS * CHUNK
NEW = "lr_soft" in e.sym                               # 2.6 has none of this: its checks fail there


def blk():
    """the block of the last tick: the engine's sample clock >> 7"""
    return samples[0] >> 7


def lre(field):
    off, fmt = dict(att=(0, "I"), touch=(4, "I"), tstart=(8, "q"), soft=(16, "I"), mfrac=(20, "H"), mbind=(22, "B"),
                    sync=(23, "B"), promo=(27, "B"))[field]
    return struct.unpack_from("<" + fmt, uc.mem_read(G + off, 8))[0]


def lle(k, field):
    off, fmt = dict(anchor=(0, "q"), cur=(64, "H"), cbuf=(66, "H"), ccount=(68, "H"), fl=(81, "B"), a0=(86, "B"),
                    pend=(87, "B"))[field]
    return struct.unpack_from("<" + fmt, uc.mem_read(lane_addr(k) + 40 + off, 8))[0]


def arena():
    return b32(st("pool") + 24) if st("pool") else 0


def free_chunks():
    a = arena()
    return bin(b32(a + 8)).count("1") + bin(b32(a + 12)).count("1") if a else 0


def ev_all(k, buf=None, n=None):
    l = lane(k)
    buf = l["buf"] if buf is None else buf
    n = l["count"] if n is None else n
    base = st("pool") + 2080 + buf * CAP * 8
    out = [struct.unpack("<II", uc.mem_read(base + 8 * i, 8)) for i in range(min(n, CAP))]
    a = arena()
    for i in range(CAP, n):
        j = i - CAP
        c = e.r8(a + 36 + buf * CHUNKS + (j >> 9))
        out.append(struct.unpack("<II", uc.mem_read(a + 1024 + (c * CHUNK + (j & 511)) * 8, 8)))
    return out


def gui():
    """one GUI frame of LIVE REC's: lr_frame (the arena once a take runs, the codes of bound reservations)"""
    e.call("lr_frame")


# the pad and its Filter (target 0x5c), the knob obj(0), a 16-step sequence on cell 0
pad_reset()
FP = PAD + 0x288 + 4
FR = PAD + 0x2BC + 4                                   # its Pan (0x5d)
wf(obj(0) + 4, 0.25)
param_at(FP, obj(0))
wf(obj(1) + 4, 0.0)
param_at(FR, obj(1))
make_seq(0, 16)
flags(play=1)
block(n=5)
slot_calls = []
e.stub(0x0809A5AC, lambda: slot_calls.append(e.r32(e.arg(1) + 0x0C) & 0xFFFFFFFF))   # stock's slot write: recorded


def pick_soft(p, target, slot, amount=1000, extra=()):
    """2.7's pick of LIVE REC on (pad p, target, slot): its record LR_CODE_PEND (PEND0 if its Amount was 0, then 100 %),
    the lane reserved (lr_soft), the slot's setup sent with LR_CODE_PEND* (as stock's set message does)"""
    code = PEND0 if amount == 0 else PEND
    mods(p, [(1000 if amount == 0 else amount, code, target, slot)] + list(extra))
    ok = call("lr_soft", 0x100 + p, target, slot, int(amount == 0)) if NEW else 0
    slot_cmd(target, slot, code, 1000 if amount == 0 else amount)
    return ok


def code_of(p, target, slot):
    cell = APP_PADS + (p >> 2) * 0xF0 + (p & 3) * 0x30
    lst, n = b32(cell + 0x10), e.r16(cell + 0x14)
    for i in range(n):
        a, s, d, k, _ = struct.unpack("<iHHhH", bytes(uc.mem_read(lst + 12 * i, 12)))
        if d == target and k == slot:
            return a, s
    return None


def lane_by(p, target, slot):
    for k in range(16):
        l = lane(k)
        if l["bound"] in (2, 3) and l["owner"] == 0x100 + p and l["target"] == target and l["slot"] == slot:
            return k
    return None


def expect(recd, pos):
    keys = [x for x in recd if x <= pos]
    return recd[max(keys) if keys else min(recd)]


def varint(v):
    out = b""
    while v >= 0x80:
        out += bytes([v & 0x7F | 0x80])
        v >>= 7
    return out + bytes([v])


def zz(d):
    d = (d + (1 << 31)) % (1 << 32) - (1 << 31)
    return ((d << 1) ^ (d >> 31)) & 0xFFFFFFFF


def raw20(T, evs, mbind=0, mfrac=1234):
    b = bytes([0x20, mbind]) + varint(mfrac) + varint(T) + varint(len(evs))
    pp = pb = 0
    for pos, bits in evs:
        b += varint(pos - pp) + varint(zz(bits - pb))
        pp, pb = pos, bits
    s_ = sum(b) & 0xFFFF
    return b + bytes([s_ & 0xFF, s_ >> 8])


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=")


def name_of(raw, sep=True):
    t = b64(raw)
    if sep:
        t = b"'".join(t[i:i + 448] for i in range(0, len(t), 448))
    return b"lv" + t


def raw10(loops, bind, L, start, evs):
    b = bytes([0x10 | loops, bind]) + varint(L) + varint(start) + varint(len(evs))
    pp = pb = 0
    for pos, bits in evs:
        b += varint(pos - pp) + varint(zz(bits - pb))
        pp, pb = pos, bits
    s_ = sum(b) & 0xFFFF
    return b + bytes([s_ & 0xFF, s_ >> 8])


MGR = 0x24078000
uc.mem_write(MGR, bytes(0x200))


def fileop(cmd):
    if cmd is None:
        e.w32(MGR + 0x120, 0)
        e.w32(MGR + 0x124, 0)
    else:
        e.w32(MGR + 0x120, 3)
        e.w32(MGR + 0x124, 4)
        uc.mem_write(MGR + 0x20 + 3 * 16 + 4, bytes([cmd]))
    e.call("lr_fileop", MGR)


SIX = [(0x5C, 0x288), (0x5D, 0x2BC), (0x90, 0x1EC), (0x91, 0x220), (0x92, 0x254), (0x62, 0x184)]
L960 = loop_of(16, 10)
ev1 = [(0, fbits(0.5)), (120, fbits(-0.25)), (777, fbits(0.125)), (3000, fbits(0.875))]
ev2 = [(0, fbits(0.3)), (400, fbits(0.6)), (L960 + 10, fbits(-0.6)), (2 * L960 - 50, fbits(0.9))]
NAMEBUF = 0x24071000


# =====================================================================================================================
# 1. the pick: a reservation only; the press binds it in its very block
used0, perm0 = st("used"), b32(PERM)
ok = pick_soft(9, 0x5C, 1)
k0 = 0
check("the pick (lr_soft): a lane reserved (LR_SOFT 3, in lre.soft), none in use (`used` unchanged), no take armed",
      NEW and ok == 1 and lane(k0)["bound"] == 3 and lre("soft") == 1 and st("used") == used0 and st("phase") == 0,
      (ok, NEW and lane(k0), NEW and lre("soft"), st("used")))
check("...its setup with LR_CODE_PEND bound the reservation's engine side (kind A, the pad's Filter)",
      NEW and e.r8(lane_addr(k0) + 40 + 79) == 1 and b32(lane_addr(k0) + 40 + 8) == PAD, NEW and e.r8(lane_addr(k0) + 40 + 79))
block(n=3)
wf(obj(0) + 4, 0.30)
flags(rec=1)
block()
b_press = blk()
check(f"REC pressed while playing (+0x143 rising, at a block {(tick_now[0] - seqs[0]['base']) % loop_of(16, 10)} ticks "
      f"into the loop): the take starts in that very block (tstart = {lre('tstart')} = the press block {b_press}), the "
      f"reservation bound and in use in it", st("phase") == 2 and lre("tstart") == b_press and st("used") & 1 and
      lane(k0)["bound"] == 2 and lre("soft") == 0, (st("phase"), lre("tstart"), b_press, st("used"), lane(k0)["bound"]))
gui()
check("...the next GUI frame gives the slot its lane's code (stock's slot write sent), its Amount as it was",
      code_of(9, 0x5C, 1) == (1000, 0x2000 | lane(k0)["gen"] << 6 | k0) and slot_calls and lle(k0, "pend") == 0,
      (code_of(9, 0x5C, 1), slot_calls))
check("...the arena taken by that frame (GUI task), its 48 chunks free", arena() != 0 and free_chunks() == 48,
      (hex(arena()), free_chunks()))
rec = {0: heard(FP)}
ramp = [0.30 + 0.01 * i for i in range(1, 140)]
for i, v in enumerate(ramp):
    wf(obj(0) + 4, v)
    block()
    rec[blk() - b_press] = heard(FP)
    if i % 12 == 0:
        gui()
n_rec = 140
flags(rec=0)
block()
b_end = blk()
T = b_end - b_press
l0 = lane(k0)
check(f"REC again {T} blocks later: one free take, T = {l0['len']} blocks (the blocks between the presses), clock "
      f"LR_SECS, loops LR_LOOPS_FREE, the end block plays position 0", l0["take"] == 1 and l0["len"] == T == n_rec and
      l0["bind"] == LR_SECS and l0["loops"] == FREE and heard(FP) == rec[0] and st("phase") == 0, (l0, T))
evs = ev_all(k0)
check(f"...{len(evs)} events: event 0 at 0 = the hand at the press, one per change, positions in blocks below T",
      evs[0] == (0, rec[0]) and len(evs) == 140 and all(a[0] < b[0] for a, b in zip(evs, evs[1:])) and evs[-1][0] < T,
      evs[:3])
bad = []
for i in range(3 * T + 5):
    block()
    pos = (blk() - b_end) % T
    if heard(FP) != expect(rec, pos):
        bad.append((pos, hex(heard(FP)), hex(expect(rec, pos))))
check(f"replay over 3 wraps: every block's parameter sum is the recorded one bit for bit (no seam at the wrap)",
      bad == [], bad[:4])
for dt in (7, 3, 23):                                  # tempo: ticks a block; the take's clock is the block
    bad = []
    for i in range(T + 3):
        block(dt)
        pos = (blk() - b_end) % T
        if heard(FP) != expect(rec, pos):
            bad.append((pos, hex(heard(FP))))
    check(f"real time: {dt} ticks a block instead of 10 (another tempo): the take plays the same blocks", bad == [], bad[:3])

code0 = 0x2000 | lane(k0)["gen"] << 6 | k0


def take_text(code, owner=0x109, target=0x5C, slot=1):
    """the Take row's state text: lr_ui_state, then liverec_ui.c's lrui_take for it (seqpage.c's order)"""
    stt = call("lr_ui_state", code, owner, target, slot)
    ptr = call("lrui_take", J3, slot, stt) if NEW else 0
    return stt, (e.cstr(b32(ptr)) if ptr else None)


check(f"the Take row of a free take: its length in seconds, {take_text(code0)} (140 blocks = 0.373 s)",
      take_text(code0) == (6, "0.4 s"), take_text(code0))
# STOP: knob alone; PLAY: from its start at once (A)
flags(play=0)
wf(obj(0) + 4, 0.25)
block(n=4)
stopped = [heard(FP) == fbits(0.25) and lane(k0)["value"] == 0.0]
for i in range(30):
    block()
    stopped.append(heard(FP) == fbits(0.25))
check("STOP: the knob alone (the lane gives 0) for as long as the transport is stopped", all(stopped), stopped[:6])
flags(play=1)
block()
b_play = blk()
check("PLAY: the take restarts from its beginning in the PLAY block (A): its first value",
      heard(FP) == rec[0] and lle(k0, "anchor") == b_play, (hex(heard(FP)), hex(rec[0]), lle(k0, "anchor"), b_play))
bad = []
for i in range(T + 10):
    block()
    pos = (blk() - b_play) % T
    if heard(FP) != expect(rec, pos):
        bad.append((pos, hex(heard(FP))))
check("...and plays on exactly from there", bad == [], bad[:3])

# manual override: the hand wins until the take's next start; LR_GRACE after a restart
while (blk() - b_play) % T != 60:
    block()
wf(obj(0) + 4, 0.9)
block()
check("the knob turned while the take plays (60 blocks in, past the grace): the lane mutes, the hand heard",
      lane(k0)["ui"] & 2 and heard(FP) == fbits(0.9), (lane(k0)["ui"], hex(heard(FP))))
k = 0
while lane(k0)["ui"] & 2 and k < 2 * T:
    block()
    k += 1
check(f"...back at the take's next start ({k} blocks later, position {(blk() - b_play) % T}), against the knob there",
      not lane(k0)["ui"] & 2 and (blk() - b_play) % T == 0 and heard(FP) == rec[0], (k, (blk() - b_play) % T))
flags(play=0)
block(n=3)
flags(play=1)
block()
b_play = blk()
moved = []
for i in range(12):                                    # the hand still settling right after PLAY: within the grace
    wf(obj(0) + 4, 0.5 + 0.01 * i)
    block()
    moved.append(lane(k0)["ui"] & 3)
check("LR_GRACE: the hand still moving in the first 12 blocks after PLAY does not mute the take (it takes the "
      "reference again)", all(m == 1 for m in moved), moved)
while (blk() - b_play) % T < GRACE + 2:
    block()
wf(obj(0) + 4, 0.1)
block()
check("...after LR_GRACE blocks a change mutes it again (2.6's rule)", lane(k0)["ui"] & 2, lane(k0)["ui"])
wf(obj(0) + 4, 0.25)

# mode B (switchable: lre.sync 1): at PLAY the take waits for its sequence's place
mb, mf = lane(k0)["value"], None
mbind, mfrac = e.r8(lane_addr(k0) + 37), e.r16(lane_addr(k0) + 38)
check(f"the take keeps its sequence's place when it began (mode B's data): sequence cell {mbind}, at {mfrac}/65536 of its "
      f"loop", mbind == 0 and 0 < mfrac < 65536, (mbind, mfrac))
uc.mem_write(G + 23, b"\1")
flags(play=0)
block(n=2)
tick_now[0] = 0
seqs[0]["base"] = 0
uc.mem_write(seq_obj(0) + 0xD00 + 0x38, struct.pack("<q", 0))
clk_write(0)
flags(play=1)
L16 = loop_of(16, 10)
waited, started_at = 0, None
for i in range(L16 // 10 + 5):
    block()
    if lane(k0)["ui"] & 1:
        started_at = tick_now[0] - 10
        break
    waited += 1
check(f"mode B: after PLAY the knob alone until the sequence reaches the take's place ({started_at} ticks, the place "
      f"{mfrac * L16 / 65536:.0f}), then the take from its start", started_at is not None and
      abs(started_at - mfrac * L16 / 65536) <= 10 and heard(FP) == rec[0], (started_at, waited, mfrac * L16 / 65536))
uc.mem_write(G + 23, b"\0")

# =====================================================================================================================
# 2. REC while stopped: armed; the take starts in the PLAY block; the end press turns stock's REC off again
flags(play=0)
block(n=3)
for tap in (1, 2, 5, 16):
    flags(held=1)
    block(n=tap)
    flags(held=0)
    block()
    armed = st("phase")
    flags(held=1)
    block()
    flags(held=0)
    block()
    check(f"stopped, a REC tap of {tap} block(s) (the held flag): armed; tapped again: disarmed",
          armed == 1 and st("phase") == 0, (armed, st("phase")))
flags(held=1)
block()
flags(held=0)
block(n=37)
flags(play=1)
block()
b_play = blk()
check("armed while stopped, PLAY 37 blocks later: the take starts in the PLAY block (tstart = that block)",
      st("phase") == 2 and lre("tstart") == b_play, (st("phase"), lre("tstart"), b_play))
for v in (0.6, 0.62, 0.7):
    wf(obj(0) + 4, v)
    block(n=3)
presses.clear()
rec_press_logic(ENGINE, 1)                             # the end press while playing: stock turns its REC on
block()
held2 = e.r8(ENGINE + 0x128D4)                         # (the button still down: stock's held byte is 1)
rec_press_logic(ENGINE, 0)
b_end2 = blk()
check("...REC pressed while playing ends it in that block (T = 9 blocks + the press block's predecessor), and stock's "
      "own REC press turns the note recording it turned on off again (held byte put back)",
      st("phase") == 0 and lane(k0)["len"] == b_end2 - b_play and len(presses) == 1 and e.r8(ENGINE + 0x143) == 0 and
      held2 == 1, (st("phase"), lane(k0)["len"], b_end2 - b_play, presses, e.r8(ENGINE + 0x143), held2))
block()
wf(obj(0) + 4, 0.25)
flags(rec2=1)                                          # + 0x144 set: no take
block()
flags(rec=1)
block()
check("+0x144 set (stock's other record state): REC starts no take", st("phase") == 0)
flags(rec2=0, rec=0)
block()
flags(rec=1)
block()
b_s = blk()
wf(obj(0) + 4, 0.33)
block(n=5)
flags(rec2=1)
block()
check("+0x144 rising during a take ends it in that block", st("phase") == 0 and lane(k0)["len"] == blk() - b_s,
      (st("phase"), lane(k0)["len"], blk() - b_s))
flags(rec2=0, rec=0)
block(n=2)
wf(obj(0) + 4, 0.25)

# =====================================================================================================================
# 3. the press timing against 2.6's lane-at-pick (the first 2.7 build armed at the GUI's frame: late, taps missed)
regs = [(a, b - a + 1) for a, b, _ in uc.mem_regions()]
snap = [(a, bytes(uc.mem_read(a, n))) for a, n in regs if n <= 0x1000000]
import copy                                            # noqa: E402
pys = (tick_now[0], samples[0], copy.deepcopy(seqs))


def restore():
    for a, d in snap:
        uc.mem_write(a, d)
    tick_now[0], samples[0] = pys[0], pys[1]
    seqs.clear()
    seqs.update(copy.deepcopy(pys[2]))


def timing(mode, off, gf):
    """the pick (2.6: lr_pick; 2.7: lr_soft) on Pan slot 0, then REC at the next loop start + off blocks; GUI frames
    every gf blocks. (tstart - press block, lane in use at the take's start)"""
    restore()
    if mode == "pick":
        c = pick(9, 0x5D, 0)
        mods(9, [(1000, c, 0x5D, 0)])
        slot_cmd(0x5D, 0, c, 1000)
    else:
        pick_soft(9, 0x5D, 0)
    target = seqs[0]["base"] + L16 + off * 10
    for n in range(3 * L16 // 10):
        if tick_now[0] == target:
            flags(rec=1)
        block()
        if n % gf == 0:
            gui()
        if st("phase") == 2:
            return lre("tstart") - blk(), bool(st("used") & 2)
    return None, None


bad = []
for gf in (1, 8, 24):
    for off in range(-4, 16):
        a = timing("pick", off, 1)
        b = timing("soft", off, gf) if NEW else (None, None)
        if a != (0, True) or b != (0, True):
            bad.append((gf, off, a, b))
check("the press timing: at every offset from 4 blocks before a loop start to 15 after, GUI frames every 1 / 8 / 24 "
      "blocks: the take starts in the press block with the lane in use there, as with 2.6's lane at the pick",
      bad == [], bad[:4])
bad = []
for gf in (1, 8, 24):
    for h in (1, 2, 4, 8, 16):
        for gp in range(0, gf, max(1, gf // 4)):
            restore()
            flags(play=0)
            block(n=2)
            pick_soft(9, 0x5D, 0)
            for n in range(60):
                if n == 5:
                    flags(held=1)
                if n == 5 + h:
                    flags(held=0)
                block()
                if (n + gp) % gf == 0:
                    gui()
            if st("phase") != 1:
                bad.append((gf, h, gp, st("phase")))
check("a REC tap while stopped, 1..16 blocks long, 5 blocks after the pick, GUI frames every 1 / 8 / 24 blocks at any "
      "phase: always armed (never missed)", NEW and bad == [], bad[:4])
restore()
c = pick(9, 0x5C, 1)                                   # a lane in use, then a take armed while stopped
mods(9, [(1000, c, 0x5C, 1)])
slot_cmd(0x5C, 1, c, 1000)
flags(play=0)
block()
flags(held=1)
block()
flags(held=0)
block()
ph_armed = st("phase")
ok = pick_soft(9, 0x5D, 0, extra=[(1000, c, 0x5C, 1)])
block()
gui()
flags(play=1)
block()
check("a pick while a take is armed joins it: its lane bound before PLAY, in use when the take starts",
      NEW and ph_armed == 1 and st("phase") == 2 and st("used") & 2 and lane(1)["bound"] == 2,
      (ph_armed, st("phase"), st("used")))
wf(obj(1) + 4, 0.4)
block(n=4)
FQ = PAD + 0x1EC + 4                                   # pad 9's target 0x90
wf(obj(3) + 4, 0.1)
param_at(FQ, obj(3))
block()                                                # (the knob's setting lands: a running take's tick sees a source
#                                                       write in the next block, test_liverec.py block())
ok = pick_soft(9, 0x90, 0, extra=[(1000, c, 0x5C, 1), (1000, PEND, 0x5D, 0)])   # a pick while the take records
block()
joined = st("used") & 4 and lane(2)["bound"] == 2
b_j = blk()
wf(obj(3) + 4, 0.2)
block(n=3)
flags(play=0)                                          # STOP ends it
block()
ej = ev_all(2) if lane(2)["take"] == 1 else []
check("a pick while the take records joins it in the next block (bound, in use), and records from there: its event 0 "
      "the hand when it joined, its change at its block", NEW and joined and ej[:1] == [(0, fbits(0.1))] and
      ej[1:2] == [(b_j + 1 - lre("tstart"), fbits(0.2))], (joined, ej[:3], b_j - lre("tstart")))
restore()

# =====================================================================================================================
# 4. pick semantics: nothing left behind; Amount restore; 'No lane'
restore()
mods(9, [])                                            # the Filter's lane goes first: nothing in use
for i in range(16):
    gui()
block(n=2)
perm0, used0 = b32(PERM), st("used")
ok = pick_soft(9, 0x5C, 2, amount=0)
r0 = call("lr_restore0", PEND0) if NEW else 0
if NEW:
    call("lr_unsoft", 0x109, 0x5C, 2)
check("a pick of LIVE REC with Amount 0 (PEND0): lr_restore0 says put the 0 back; another Source picked (lr_unsoft): "
      "the reservation gone, nothing in use, no soft lane left", NEW and r0 == 1 and lre("soft") == 0 and
      st("used") == used0 and lane(0)["bound"] == 0, (r0, NEW and lre("soft"), st("used")))
gens = []
for i in range(40):                                    # crossing LIVE REC 40 times with the encoder
    pick_soft(9, 0x5C, 2)
    gens.append(lane(0)["gen"])
    call("lr_unsoft", 0x109, 0x5C, 2) if NEW else None
check("crossing LIVE REC 40 times: no lane in use and no reservation left after, the permanent allocator moved at "
      "most once (the pool at the first pick)", NEW and lre("soft") == 0 and st("used") == used0 and
      b32(PERM) - perm0 <= 67616, (NEW and lre("soft"), st("used"), b32(PERM) - perm0))
restore()
pick_soft(9, 0x5C, 2, amount=0)
flags(rec=1)
block()
gui()
cd = code_of(9, 0x5C, 2)[1]
r_before = call("lr_restore0", cd) if NEW else 0
wf(obj(0) + 4, 0.7)
block(n=3)
flags(rec=0)
block()
r_after = call("lr_restore0", cd) if NEW else 1
check("...bound at a press, no take yet: still put back; once a take is recorded on it: kept",
      NEW and r_before == 1 and r_after == 0, (r_before, r_after))
restore()
for i in range(16):                                    # every lane in use: the 17th pick has none
    pick(i, 0x5C if i else 0x5D, 0)
ok = pick_soft(9, 0x5C, 1)
check("no free lane: the pick reserves none, its Take state 'No lane' (LR_UI_NOLANE 5)", NEW and ok == 0 and
      call("lr_ui_state", PEND, 0x109, 0x5C, 1) == 5, (ok, call("lr_ui_state", PEND, 0x109, 0x5C, 1) if NEW else None))
restore()
# a send (FX 1 of pad 9) picked LIVE REC: fxsend.c routes its mix to the reserved lane (the press reads it in its
# block), and a send whose LIVE REC slot has no lane is a LIVE REC send all the same (a fader at 0 stays closed)
mods(9, [])
for i in range(16):
    gui()
block(n=2)
e.w32(0x24002E6C, 0xC0380000)
uc.mem_write(0xC0380000, bytes(0x1000))
pick_soft(9, 0xD9, 1, extra=[(300, 5, 0xD9, 2)])       # LIVE REC on slot 1, LFO 2 on slot 3 of the same send
ks = lane_by(9, 0xD9, 1)
for i in range(16):
    e.call("fxs_frame")
lrm, nib = b32(ST + 208), e.r8(ST + 208 + 16 + 9)      # fxsend.c struct fxs_lr: lrm, lr[] (s[] index 18: byte 9, low)
check("a send picked LIVE REC (FX 1, an LFO slot beside it): fxsend.c marks it LIVE REC (no fader-0 opening) and routes "
      "its mix to the reserved lane", NEW and ks is not None and lrm >> 18 & 1 and (nib & 0xF) == ks, (ks, hex(lrm), nib))
for i in range(16):
    pick(i, 0x5C if i != 9 else 0x5D, 0)               # every lane in use
mods(9, [(1000, PEND, 0xDA, 1), (300, 5, 0xDA, 2)])    # FX 2: LIVE REC with no lane, LFO 2 beside it
for i in range(16):
    e.call("fxs_frame")
check("...a send whose LIVE REC slot got no lane ('No lane'): a LIVE REC send all the same (marked, a fader at 0 stays "
      "closed)", NEW and b32(ST + 208) >> 19 & 1 and call("lr_ui_state", PEND, 0x109, 0xDA, 1) == 5, hex(b32(ST + 208)))
restore()
uc.mem_write(ST, bytes(8))                             # no pool yet, and no room for one
e.w32(HEAP, b32(PERM) + 67616 + 0x10000)
ok = pick_soft(9, 0x5C, 1)
check("no room for the pool: no reservation, the permanent allocator untouched (no hang), 'No lane'",
      NEW and ok == 0 and st("pool") == 0 and call("lr_ui_state", PEND, 0x109, 0x5C, 1) == 5, (ok, hex(st("pool"))))
restore()

# a slot still waiting for its REC press (no take yet, no lane in use) pasted onto another pad: the GUI's frame gives the
# copy a lane of its own, so the next REC records that pad's hand too - with the first pad's slot kept, or given to another
# Source before the press
PADC, got = 0x2406A000, []
for drop in (False, True):
    restore()
    mods(9, [])
    mods(14, [])
    for i in range(20):
        gui()
    block(n=2)
    pick_soft(9, 0x5C, 1)
    amt, c9 = code_of(9, 0x5C, 1)
    block(n=2)
    pad_reset(PADC, 0x0302)
    wf(obj(2) + 4, 0.25)
    param_at(PADC + 0x288 + 4, obj(2))
    mods(14, [(amt, c9, 0x5C, 1)])                     # the paste: pad 14's slot holds pad 9's code
    slot_cmd(0x5C, 1, c9, amt, pad=PADC)
    for i in range(20):
        gui()
    block()
    if drop:
        call("lr_unsoft", 0x109, 0x5C, 1) if NEW else None
        mods(9, [])
        for i in range(20):
            gui()
        block(n=2)
    slot_cmd(0x5C, 1, code_of(14, 0x5C, 1)[1], amt, pad=PADC)    # (its setup again, as stock's slot write sends it)
    block()
    flags(rec=1)
    block()
    for i in range(10):                                # the pasted pad's hand, one move a block
        wf(obj(2) + 4, 0.25 + 0.05 * (i + 1))
        block()
        gui() if i % 2 else None
    flags(rec=0)
    block(n=2)
    gui()
    k = lane_by(14, 0x5C, 1)
    got.append(None if k is None else (lane(k)["take"], lane(k)["count"]))
check("a slot waiting for its REC press pasted onto another pad: the copy has its own lane and the next REC records its "
      "hand (the press and 10 moves: 11 events), the first pad's slot kept or gone to another Source",
      NEW and got == [(1, 11), (1, 11)], got)
restore()

# the clock table (backup SRAM) as a power loss leaves it: its magic wrong, every slot random words. No slot is followed:
# REC while playing takes the bar, nothing faults
bad = []
for seed in range(60):
    r_ = random.Random(seed)
    restore()
    for c in range(16):
        if c in seqs:
            seqs[c]["play"] = False
    pick_soft(9, 0x5C, 1)
    e.w32(CLK, r_.getrandbits(32))
    for c in range(17):
        uc.mem_write(CLK + 8 + 16 * c, r_.randbytes(16))
    try:
        flags(rec=1)
        block()
        at = (st("phase"), lre("mbind"))
        for i in range(4):
            wf(obj(0) + 4, r_.uniform(-1, 1))
            block()
        flags(rec=0)
        block(n=2)
        if at != (2, 16):
            bad.append((seed, at))
    except Exception as x:                             # noqa: BLE001  (a bad address read: the emulator stops there)
        bad.append((seed, repr(x)[:80]))
check("REC while playing on a clock table of random words (backup SRAM after a power loss, 60 of them): no slot followed, "
      "no fault, the take placed on the bar", NEW and bad == [], (len(bad), bad[:3]))
restore()

ENG = eng_range()
# =====================================================================================================================
# 5. a long take: 60 s of a change in every block, kept whole, replayed bit for bit
def fresh(p=9, target=0x5C, slot=1, extra=()):
    """restore, every lane let go, then a pick of LIVE REC on (p, target, slot)"""
    restore()
    mods(9, [])
    for i in range(16):
        gui()
    block(n=2)
    pick_soft(p, target, slot, extra=extra)
    return lane_by(p, target, slot)


def val(i):
    return struct.unpack("<f", struct.pack("<f", ((i * 7919) % 20011) * 1e-4 - 1.0))[0]


kl = fresh()
NL = 22500
wf(obj(0) + 4, val(0))
flags(rec=1)
block()
b_s = blk()
gui()
for i in range(1, NL + 1):
    wf(obj(0) + 4, val(i))
    block()
    if i % 12 == 0:
        gui()
flags(rec=0)
block()
b_e = blk()
L5 = lane(kl)
ev5 = ev_all(kl)
want5 = [(i, fbits(val(i))) for i in range(NL + 1)]
check(f"a 60 s take (22,500 blocks, the knob moved in every one): T = {L5['len']}, all {L5['count']} events kept, in "
      f"{48 - free_chunks()} chunks of the arena", L5["take"] == 1 and L5["len"] == NL + 1 == b_e - b_s and
      L5["count"] == NL + 1 and ev5 == want5 and 48 - free_chunks() == -(-(NL + 1 - CAP) // CHUNK),
      (L5, 48 - free_chunks(), ev5[:2] == want5[:2]))
check("...its Take row: '60.0 s'", take_text(0x2000 | lane(kl)["gen"] << 6 | kl) == (6, "60.0 s"),
      take_text(0x2000 | lane(kl)["gen"] << 6 | kl))
bad, hb = [], []
for i in range(NL + 1 + 600):
    block()
    pos = (blk() - b_e) % (NL + 1)
    if struct.unpack("<I", struct.pack("<f", lane(kl)["value"]))[0] != fbits(val(pos)):
        bad.append((pos, lane(kl)["value"], val(pos)))
    if pos in (0, 1, 383, 384, 385, 895, 896, 897, NL - 1, NL) and heard(FP) != fbits(val(pos)):
        hb.append(pos)
check("...replayed over its whole length and across its wrap: every block's value the recorded one, the parameter "
      "sum bit for bit at the buffer and chunk edges and the wrap", bad == [] and hb == [], (bad[:3], hb))
while lpos_k := (blk() - lle(kl, "anchor")) % (NL + 1):
    if 1000 <= lpos_k <= 20000:
        break
    block()
want_s = fbits(val((blk() - lle(kl, "anchor")) % (NL + 1)))
slot_cmd(0x5C, 1, 0x2000 | lane(kl)["gen"] << 6 | kl, 1000)   # its own setup sent again in a block
check(f"its own slot setup in a block {lpos_k} events in (past its buffer): that block plays the take's value there (the "
      f"setup's resume reads the arena), not the knob", heard(FP) == want_s, (hex(heard(FP)), hex(want_s)))
long_snap = [(a, bytes(uc.mem_read(a, n))) for a, n in regs if n <= 0x1000000]
long_py = (tick_now[0], samples[0], copy.deepcopy(seqs))


def restore_long():
    for a, d in long_snap:
        uc.mem_write(a, d)
    tick_now[0], samples[0] = long_py[0], long_py[1]
    seqs.clear()
    seqs.update(copy.deepcopy(long_py[2]))


# the seek: a pasted copy (its own lane, the original's start, no anchor) of a long take plays in phase from its first
# block; its cursor put by binary search (2.6's walk would be thousands of events)
e.w32(lane_addr(kl) + 24, (blk() + 3) % (NL + 1))     # start: the next block plays position NL - 1
uc.mem_write(lane_addr(kl) + 40, struct.pack("<q", 1 << 62))   # anchor: none (lle_fresh, as lr_clone leaves it)
uc.mem_write(lane_addr(kl) + 40 + 64, b"\0\0")       # cursor 0
n_seek = [0]
hs = uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: n_seek.__setitem__(0, n_seek[0] + 1), begin=ENG[0], end=ENG[1] - 1)
block()
uc.hook_del(hs)
pos = (NL - 1)
check(f"a copy's first block over a 22,501-event take: the value at position {pos} at once (in phase), the whole "
      f"engine's block {n_seek[0]} instructions (<= 1,600: binary search)", lane(kl)["value"] == val(pos) and
      n_seek[0] <= 1600, (lane(kl)["value"], val(pos), n_seek[0]))

# =====================================================================================================================
# 6. out of chunks: the old take gives its chunks up first, then every lane ends in the same block, one REC press
restore_long()
k2 = lane_by(9, 0x5D, 0) or 0
pick_soft(9, 0x5D, 0, extra=[(1000, 0x2000 | lane(kl)["gen"] << 6 | kl, 0x5C, 1)])
k2 = lane_by(9, 0x5D, 0)
block()
presses.clear()
flags(rec=1)
block()
gui()
b_s = blk()
i = 0
while st("phase") == 2 and i < 30000:
    i += 1
    wf(obj(0) + 4, val(i))
    wf(obj(1) + 4, val(i + 5))
    block()
    if i % 12 == 0:
        gui()
la, lb = lane(kl), lane(k2)
check(f"two lanes moved in every block, the first with a 22,501-event take (44 chunks): its old take gave its chunks "
      f"up, then the arena ran out; both takes end in the same block (T {la['len']} / {lb['len']}), one stock REC press "
      f"(its held byte, + 0x128d4, back to the 0 it was), every chunk held by the two new takes", la["take"] == 1 and
      lb["take"] == 1 and la["len"] == lb["len"] == blk() - b_s and len(presses) == 1 and
      e.r8(ENGINE + 0x143) == 0 and e.r8(ENGINE + 0x128D4) == presses[0][2] == 0 and free_chunks() == 0 and
      la["count"] + lb["count"] == 2 * CAP + CHUNKS * CHUNK,
      (la, lb, presses, e.r8(ENGINE + 0x128D4), free_chunks(), i))
ea = ev_all(kl)
check("...the first lane's take is its moves from the take's start, event for event (event 0: the hand at the press)",
      ea == [(0, fbits(val(NL)))] + [(j, fbits(val(j))) for j in range(1, len(ea))], ea[:3])
flags(rec=0)
block(n=2)

# no room for the arena: a take ends where a buffer fills (LR_CAP events)
kl = fresh()
e.w32(st("pool") + 24, 0)                              # the arena not taken yet ...
e.w32(st("pool") + 28, 0)
e.w32(HEAP, b32(PERM) + 197632 + 0x10000)              # ... and 16 bytes short of its room
presses.clear()
flags(rec=1)
block()
gui()
for i in range(1, 500):
    wf(obj(0) + 4, val(i))
    block()
    if st("phase") == 0:
        break
check(f"no room for the arena (refused, no hang): the take ends where its buffer fills: {lane(kl)['count']} events, "
      f"one stock REC press, its held byte put back to 0", NEW and arena() == 0 and b32(st("pool") + 28) & 1 and
      lane(kl)["count"] == CAP and lane(kl)["take"] == 1 and len(presses) == 1 and
      e.r8(ENGINE + 0x128D4) == presses[0][2] == 0, (hex(arena()), lane(kl), presses, e.r8(ENGINE + 0x128D4)))
flags(rec=0)
block()
restore()

# the arena not taken yet at the 385th event (neither the GUI nor the disk task ran): the take ends there, nothing dropped
kl = fresh()
e.w32(st("pool") + 24, 0)
e.w32(st("pool") + 28, 0)
presses.clear()
wf(obj(0) + 4, val(0))
flags(rec=1)
block()
b_s = blk()
for i in range(1, 500):
    wf(obj(0) + 4, val(i))
    block()
    if st("phase") == 0:
        break
ll = lane(kl)
check(f"no arena at the 385th event (no GUI frame, no disk pass since the REC press, {ll['len']} blocks): the take ends "
      f"there with every one of its {ll['count']} events, a change in every block and none left out, one stock REC press, "
      "its held byte put back to 0",
      arena() == 0 and st("phase") == 0 and ll["take"] == 1 and ll["count"] == CAP and ll["len"] == blk() - b_s and
      ev_all(kl) == [(j, fbits(val(j))) for j in range(CAP)] and len(presses) == 1 and e.r8(ENGINE + 0x143) == 0 and
      e.r8(ENGINE + 0x128D4) == presses[0][2] == 0,
      (hex(arena()), st("phase"), ll, presses, e.r8(ENGINE + 0x128D4)))
flags(rec=0)
block()
restore()

# the disk task takes the arena when a take runs and the GUI has not yet
kl = fresh()
e.w32(st("pool") + 24, 0)
e.w32(st("pool") + 28, 0)
flags(rec=1)
block()
MGR = 0x24078000
uc.mem_write(MGR, bytes(0x200))
e.call("lr_fileop", MGR)
check("a take running, the GUI not there yet: the disk task's pass takes the arena (lr_fileop)", NEW and arena() != 0,
      hex(arena()))
flags(rec=0)
block()

# six lanes with takes, all re-recorded in one take (2.6: four spare buffers; a fifth kept its old take silently)
restore()
mods(9, [])
for i in range(16):
    gui()
block(n=2)
recs6 = []
for j, (t, off) in enumerate(SIX):
    wf(obj(4 + j) + 4, 0.1 * j)
    param_at(PAD + off + 4, obj(4 + j))
    recs6.append((1000, PEND, t, 0))
mods(9, recs6)
for t, off in SIX:
    call("lr_soft", 0x109, t, 0, 0) if NEW else None
    slot_cmd(t, 0, PEND, 1000)
ks = [lane_by(9, t, 0) for t, _ in SIX]
for take in (1, 2):
    flags(rec=1)
    block()
    gui()
    for i in range(6):
        for j in range(6):
            wf(obj(4 + j) + 4, 0.1 * j + 0.01 * i + take)
        block()
    flags(rec=0)
    block()
    gui()
lasts = [lane(k)["take"] == 1 and ev_all(k)[-1][1] == fbits(0.1 * j + 0.05 + 2) for j, k in enumerate(ks)] if NEW else []
check("six lanes with takes re-recorded in one take: all six have their new take (in place once the four spare "
      "buffers are taken)", NEW and all(lasts) and len(lasts) == 6, lasts)

# =====================================================================================================================
# 7. preset.xml: format 0x20 (liverec_xml.c), streamed past xbuf, read back, saved again byte for byte
uc.mem_map(0x30000000, 0x100000) if not any(a <= 0x30000000 < b for a, b, _ in uc.mem_regions()) else None
NAMEBIG = 0x30000000
written = []
heap_calls = []
from unicorn.arm_const import UC_ARM_REG_SP   # noqa: E402
fw_sp = []
e.stub(0x08086A06, lambda: (written.append(bytes(uc.mem_read(e.arg(1), e.arg(2)))), e.w32(e.arg(3), e.arg(2)),
                            fw_sp.append(uc.reg_read(UC_ARM_REG_SP))))
e.stub(0x08044404, lambda: heap_calls.append(1))
e.w32(0x24020084, 0x24072000)                         # the FIL the writer prints through


def load_name(nm):
    """the loader's read of src="lv..." (lr_xml_code), the load's end and the GUI's claim: (lane, code)"""
    a = NAMEBIG if len(nm) > 0xF00 else NAMEBUF
    uc.mem_write(a, nm + b"\0")
    fileop(0x22)
    block()
    e.call("lr_xml_code", a, count=100_000_000)
    c = uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF
    mods(9, [(1000, c, 0x5C, 1)])
    fileop(5)
    gui()
    slot_cmd(0x5C, 1, c, 1000)                         # the loader's slot setup (the engine binds the lane)
    block()
    fileop(None)
    return c & 0x3F, c


def save(code):
    written.clear()
    del heap_calls[:]
    e.w32(0x24020084, 0x24072000)                     # the FIL the writer prints through
    e.call("lr_xml_name", code, count=100_000_000)
    r = uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF
    return r, (bytes(uc.mem_read(r, 4096)).split(b"\0")[0] if r else b"".join(written))


rnd = random.Random(27)
restore()
TL = 300000
evl = [(0, fbits(0.25))]
for i in range(1, TAKE_MAX):
    evl.append((evl[-1][0] + rnd.randint(1, 12), rnd.getrandbits(1) << 31 | rnd.randint(1, 254) << 23 | rnd.getrandbits(23)))
TL = evl[-1][0] + 7
raw = raw20(TL, evl)
kx, cx = load_name(name_of(raw, sep=False))
lx = lane(kx)
check(f"a {TAKE_MAX}-event take ({len(raw):,} B, {len(b64(raw)):,} characters) loads into one lane: a free take (T, "
      f"mbind, mfrac), every event bit for bit, the whole arena", NEW and lx["take"] == 1 and lx["count"] == TAKE_MAX and
      lx["len"] == TL and lx["loops"] == FREE and lx["start"] == START_NOW and e.r8(lane_addr(kx) + 37) == 0 and
      e.r16(lane_addr(kx) + 38) == 1234 and ev_all(kx) == evl and free_chunks() == 0, (lx, free_chunks()))
check(f"...its Take row: whole seconds from 100 s ({TL} blocks: {take_text(cx)[1]!r})",
      take_text(cx) == (6, f"{(TL + 187) // 375} s"), take_text(cx))
r1, s1 = save(cx)
want = b' src="lv' + b64(raw) + b'"'
check(f"its save: streamed into the file (f_write in {len(written)} pieces of the pool's xbuf), the bytes attr_str "
      f"would write (' src=\"lv' + base64 + '\"'), no name returned (modsources writes none), no heap",
      NEW and r1 == 0 and s1 == want and not heap_calls, (r1, s1[:30], len(s1), len(want), len(heap_calls)))
STACK0 = 0x2407F000                                   # emu.py's STACK: lr_xml_name's caller's sp
depth = STACK0 - min(fw_sp) if fw_sp else None
check(f"...every f_write of the stream called from lr_xml_name's own frame: {depth} bytes of stack from its caller (<= 144; "
      f"with sx_src_name_b2's 16 that is 8 more than stock's own deepest f_write of the save, params -> attr_num -> Print: "
      f"96 + 40 + 56 against modsources' 40 + 160)", depth is not None and depth <= 144, depth)
kx2, cx2 = load_name(s1[6:-1])
r2, s2 = save(cx2)
check("...read back and saved again: byte for byte the same", NEW and s2 == s1 and ev_all(kx2) == evl, (len(s2), len(s1)))
n_seek, worst, bad = [0], (0, 0), []
hs = uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: n_seek.__setitem__(0, n_seek[0] + 1), begin=ENG[0], end=ENG[1] - 1)
for pos in [TL - 1, 0, evl[-1][0], evl[1][0] - 1, evl[CAP][0], evl[CAP + 5 * CHUNK][0]] + \
        [random.Random(960 + i).randrange(TL) for i in range(60)]:
    e.w32(lane_addr(kx2) + 24, (blk() + 1 - pos) % TL)          # its start: the next block plays position pos
    uc.mem_write(lane_addr(kx2) + 40, struct.pack("<q", 1 << 62))   # anchor: none (a pasted copy's first block)
    uc.mem_write(lane_addr(kx2) + 40 + 64, b"\0\0")
    n_seek[0] = 0
    block()
    want_v = max(x for x in evl if x[0] <= pos)[1] if pos else evl[0][1]
    if fbits(lane(kx2)["value"]) != want_v:
        bad.append((pos, hex(fbits(lane(kx2)["value"])), hex(want_v)))
    worst = max(worst, (n_seek[0], pos))
uc.hook_del(hs)
check(f"a copy's first block over the full {TAKE_MAX} events, at 66 positions (both ends, the buffer and a chunk edge): the "
      f"value there at once, the whole engine's block {worst[0]} instructions at most (<= 1,600: 15 steps of a binary "
      f"search)", bad == [] and 0 < worst[0] <= 1600, (bad[:3], worst))
mid = evl[:300]
rawm = raw20(mid[-1][0] + 3, mid)
km, cm = load_name(name_of(rawm))
rm, sm = save(cm)
check(f"a 300-event take: its name fits xbuf and is returned as a 0x10 take's is ('lv', a \"'\" every 448 characters)",
      NEW and rm != 0 and sm == name_of(rawm) and ev_all(km) == mid, (sm[:20], len(sm)))
evf = ev_all(km)
fc = free_chunks()
bad = []
for label, nm in [("sum", name_of(rawm[:-2] + bytes([rawm[-2] ^ 1, rawm[-1]]))),
                  ("truncated", name_of(rawm[:-5])),
                  ("T 0", name_of(raw20(0, mid))),
                  ("count 0", name_of(raw20(100, []))),
                  ("a position at T", name_of(raw20(mid[-1][0], mid))),
                  ("event 0 not at 0", name_of(raw20(5000, [(3, 0)] + mid[1:]))),
                  ("NaN", name_of(raw20(5000, mid[:10] + [(mid[10][0], 0x7FC00000)]))),
                  ("mbind 17", name_of(raw20(5000, mid, mbind=17))),
                  ("count past LR_TAKE_MAX", name_of(raw20(TL + 99, evl + [(TL + 5, 0)]), sep=False)),
                  ("a bad character", name_of(rawm)[:40] + b"*" + name_of(rawm)[41:])]:
    k_, c_ = load_name(nm)
    if lane(k_)["take"] != 0 or free_chunks() != fc:
        bad.append((label, lane(k_)["take"], free_chunks()))
check("corrupt 0x20 names (each rule broken alone, a long one past LR_TAKE_MAX) load as an empty lane and leave every "
      "chunk free", NEW and bad == [], bad)
nm_p = NAMEBUF
uc.mem_write(nm_p, b"lv.\0")
check("\"lv.\" (a slot saved waiting for its REC press) reads back as LR_CODE_PEND, no lane taken",
      call("lr_xml_code", nm_p) == PEND, hex(call("lr_xml_code", nm_p)))

# the save pins the take's buffer: a Clear meanwhile defers its chunks, the buffer is no capture's until the pin goes
restore()
kx, cx = load_name(name_of(raw20(TL, evl[:3000]), sep=False))
a = arena()
fc0 = free_chunks()
buf = lane(kx)["buf"]
call("lr_pin", a, 0, buf) if NEW else None
call("lr_clear", cx)
block()
d_mid = free_chunks()
deferred = bin(b32(a + 16)).count("1") + bin(b32(a + 20)).count("1")
wf(obj(0) + 4, 0.71)
flags(rec=1)
block()
wf(obj(0) + 4, 0.72)
block(n=2)                                             # (the turn lands in its block, the next tick records it)
cbuf, rec_now = lle(kx, "cbuf"), (lane(kx)["ui"] & 4, lle(kx, "ccount"))
flags(rec=0)
block()
call("lr_unpin", a, 0) if NEW else None
check(f"the save's pin: a Clear while pinned puts the take's {deferred} chunks in `defer` (free stays {d_mid}), a capture "
      f"then ({rec_now[1]} events) never takes the pinned buffer ({buf}: it is in {cbuf}); unpinned, they are free again",
      NEW and deferred == 6 and d_mid == fc0 and rec_now == (4, 2) and cbuf != buf and free_chunks() == fc0 + 6,
      (deferred, d_mid, fc0, rec_now, cbuf, buf, free_chunks()))


def buf_bytes(b, n):
    """what a reader of buffer b's n events reads: its short part, its chunk list, its chunks"""
    a_, nc = arena(), -(-(n - CAP) // CHUNK)
    lst = bytes(uc.mem_read(a_ + 36 + b * CHUNKS, nc))
    return bytes(uc.mem_read(st("pool") + 2080 + b * CAP * 8, CAP * 8)), lst, \
        b"".join(bytes(uc.mem_read(a_ + 1024 + c_ * CHUNK * 8, CHUNK * 8)) for c_ in lst)


bad = []
for r, who in ((0, "save"), (1, "paste's copy")):
    for cleared in (False, True):
        restore()
        kx, cx = load_name(name_of(raw20(TL, evl[:3000]), sep=False))
        a, buf, fc0 = arena(), lane(kx)["buf"], free_chunks()
        wf(obj(0) + 4, 0.5)
        block(n=2)
        call("lr_pin", a, r, buf)                      # the reader is at it ...
        was = buf_bytes(buf, 3000)
        if cleared:
            call("lr_clear", cx)
            block()
        flags(rec=1)                                   # ... the lane's hand moves in a take meanwhile
        block()
        moves = [0.1 + 0.01 * i for i in range(40)]
        for v in moves:
            wf(obj(0) + 4, v)
            block()
        block()
        during = (lle(kx, "cbuf"), lane(kx)["ui"] & 4, buf_bytes(buf, 3000) == was)
        flags(rec=0)
        block()
        after = buf_bytes(buf, 3000) == was            # committed: the old buffer let go of, the reader still on it
        flags(rec=1)                                   # a second take: the pinned buffer is a spare now, still not taken
        block()
        wf(obj(0) + 4, 0.9)
        block(n=2)
        flags(rec=0)
        block()
        again = buf_bytes(buf, 3000) == was
        call("lr_unpin", a, r)
        l_ = lane(kx)
        if not (during[0] != buf and during[1] and during[2] and after and again and l_["take"] == 1 and
                l_["buf"] != buf and free_chunks() == fc0 + 6):
            bad.append((who, cleared, during, buf, after, again, l_["take"], l_["buf"], free_chunks(), fc0))
        elif [x[1] for x in ev_all(kx)] != [fbits(moves[-1]), fbits(0.9)]:
            bad.append((who, cleared, ev_all(kx)[:3]))
check("a buffer pinned by the save or by a paste's copy, its lane's hand moved in a take meanwhile (its 3,000-event take "
      "there, or cleared), then in a second one: both record into another buffer, the pinned one's events, chunk list and "
      "chunks byte for byte as they were until the pin goes, its 6 chunks free after", NEW and bad == [], bad[:3])

# =====================================================================================================================
# 8. 2.6 takes (format 0x10): load, replay and save exactly as 2.6
restore()
mods(9, [])
for i in range(16):
    gui()
block(n=2)
digest_in = []
for loops, evs, start in ((1, ev1, 1234), (2, ev2, 4321)):
    nm = name_of(raw10(loops, 0, L960, start, evs))
    wf(obj(0) + 4, 0.25)                               # the hand before the take is loaded (a move after: manual)
    k_, c_ = load_name(nm)
    l_ = lane(k_)
    _, sv = save(c_)
    T_ = loops * L960
    bad = []
    muted_at = resumed = None
    for i in range(int(2.5 * T_ / 10)):
        now = tick_now[0]                                # the tick reads the block before's clock
        if i == 50:
            wf(obj(0) + 4, 0.6)                          # a manual move: the hand wins until the next pass start
            muted_at = now
        block()
        pos = (now - start) % T_
        want = expect({p: b for p, b in evs}, pos)
        k_pass = (pos >= L960) if loops == 2 else 0
        if muted_at is not None and resumed is None:
            started = (now - start) % T_ < 10 or (loops == 2 and L960 <= (now - start) % T_ < L960 + 10)
            if now > muted_at and started:
                resumed = now
        want_h = want if (muted_at is None or resumed is not None and now >= resumed) else fbits(0.6)
        if heard(FP) != want_h:
            bad.append((i, pos, hex(heard(FP)), hex(want_h)))
        digest_in.append(heard(FP))
    check(f"a 2.6 {loops}-loop take (0x10) loaded: played as 2.6's play() does it (its sequence's clock, pos = (now - start) "
          f"mod {T_}, a manual move muting it until the next pass start), every block; saved back byte for byte",
          bad == [] and sv == nm, (bad[:3], sv[:20], nm[:20]))

# 2.6 takes on six parameters at once, through tempo changes, a manual move, STOP / PLAY: every block's sums identical
# to 2.6's build (the digest below was taken there with this scenario), and the engine no dearer per block
# --- SECTION 9 (self-contained: the same on 2.6's build) ---
import hashlib   # noqa: E402
flags(play=0, rec=0, rec2=0, held=0)
block(n=2)
tick_now[0] = 0
samples[0] = 2_000_000
make_seq(0, 16)
wf(obj(0) + 4, 0.25)
flags(play=1)
block()
specs = [(1, 0, 1234, ev1), (2, 0, 4321, ev2), (1, 16, 3000, ev1), (2, 16, 77, ev2), (1, 0, 0, ev2[:2]), (2, 0, 7000, ev1)]
fileop(0x22)
block()
codes6 = []
for j, (loops, bind, start, evs) in enumerate(specs):
    Lj = L960 if bind == 0 else 3840
    uc.mem_write(NAMEBUF, name_of(raw10(loops, bind, Lj, start % (loops * Lj), evs)) + b"\0")
    codes6.append(call("lr_xml_code", NAMEBUF))
recs6 = [(1000, c_, SIX[j][0], 1) for j, c_ in enumerate(codes6)]
for j, (t, off) in enumerate(SIX):
    wf(obj(4 + j) + 4, 0.05 * j)
    param_at(PAD + off + 4, obj(4 + j))
mods(9, recs6)
fileop(5)
gui()
for j, (t, off) in enumerate(SIX):
    slot_cmd(t, 1, codes6[j], 1000)
block()
fileop(None)
hd = hashlib.sha256()
n_c = [0]
hc = uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: n_c.__setitem__(0, n_c[0] + 1), begin=ENG[0], end=ENG[1] - 1)
cost_blocks = 0
for i in range(900):
    if i == 200:
        wf(obj(6) + 4, 0.77)                           # a manual move on the third
    if i == 400:
        flags(play=0)
    if i == 430:
        flags(play=1)
    block(7 if 300 <= i < 600 else 10)
    if i < 150:
        cost_blocks += 1
    if i == 149:
        uc.hook_del(hc)
    for t, off in SIX:
        hd.update(struct.pack("<I", heard(PAD + off + 4)))
DIGEST_26 = "46dd979b08d118d42e381db1e7f2dfc0f45443cbf2bee31cb7fe4a143f247c29"   # 2.6 (HEAD 1a1c9c7), this scenario
COST_26 = 1686.6                                       # 2.6's engine, the same blocks
print(f"COST 2.6 takes: six playing, {n_c[0] / cost_blocks:.1f} instructions a block; digest {hd.hexdigest()}")
check(f"six 2.6 takes (1 / 2 loops, a sequence's clock and the bar's) through tempo changes, a manual move, STOP and "
      f"PLAY: every block's six sums identical to 2.6's build (digest)", hd.hexdigest() == DIGEST_26, hd.hexdigest())
check(f"...the engine's cost a block with them playing: {n_c[0] / cost_blocks:.1f} instructions (2.6: {COST_26})",
      n_c[0] / cost_blocks <= COST_26, n_c[0] / cost_blocks)

# =====================================================================================================================
# knob takes (2.7): Pitch's knob is an int of the pad (+ 0x120: stock's event 0x39 writes it), no entry of its sum. A
# take of it records that int (LR_LOOPS_KNOB, format 0x21) and plays it as stock's own knob message (FUN_080518dc onto
# the engine's list of the block; here its handler's write is done at the post, as the block's drain would do it)
KF = PAD + 0x120
posts = []


def post_stub():
    m = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1) & 0xFFFFFFFF, 24))
    posts.append((blk(), m))
    if m[0] == 0x39 and struct.unpack_from("<I", m, 8)[0] == 0x0201 and struct.unpack_from("<I", m, 12)[0] == 0x5C:
        uc.mem_write(KF, m[16:20])


e.stub(0x080518DC, post_stub)
kk = fresh(9, 0x5C, 1)
e.w32(KF, 0)
block(n=2)
flags(rec=0)
block()
flags(rec=1)
block()
KTURN = []


def kturn():                                           # a turn: stock's handler writes the int in the block's event
    if KTURN:                                          # drain, after LIVE REC's tick (the render here)
        e.w32(KF, KTURN.pop(0) & 0xFFFFFFFF)


renders.append(kturn)
KINTS = [3000, -7000, 12000, -1500, 6000]
for v in KINTS:
    KTURN.append(v)
    block(n=6)
flags(rec=0)
block()
renders.remove(kturn)
kl, kev = lane(kk), ev_all(kk)
kT = kl["len"]
check(f"a knob take (Pitch, no entry in its sum): REC to REC records the knob's int (LR_LOOPS_KNOB), event 0 the knob "
      f"at the press, each turn at the block it landed in (1, 7, ...), the ints exactly ({len(kev)} events, T {kT})",
      kl["take"] == 1 and kl["loops"] == 4 and kev == [(0, 0)] + [(1 + 6 * i, v & 0xFFFFFFFF) for i, v in
                                                                   enumerate(KINTS)] and kT == 31, (kl["loops"], kev, kT))
posts.clear()
kb1 = blk()
block(n=kT)
got = [(b - kb1, struct.unpack_from("<i", m, 16)[0]) for b, m in posts if m[0] == 0x39]
want_ = [(pos, struct.unpack("<i", struct.pack("<I", h))[0]) for pos, h in kev if pos > 0] + [(kT, 0)]
check(f"...it plays from the end press as stock's knob message (0x39, pad 0x0201, Pitch, the int) in the block of each "
      f"event, its start again after T blocks, one message a change ({len(got)} in one pass)", got == want_ and
      all(struct.unpack_from("<II", m, 4) == (0, 0x0201) for _, m in posts), (got, want_))
e.w32(KF, 500)                                         # a turn while it plays: the hand wins
posts.clear()
block(n=kT - 1)
check("...a turn while it plays (past the grace): no message until its next start, the knob stays where the hand put it",
      not posts and e.r32(KF) == 500, (posts[:2], e.r32(KF)))
block()
check("...at its next start it plays again (event 0: the knob at the press)", posts and
      struct.unpack_from("<i", posts[-1][1], 16)[0] == 0, posts[-1:])
block(n=8)
flags(play=0)
posts.clear()
block()
check("...STOP: the knob alone (the hand's int back as stock's message: 500, the turn)", posts and
      struct.unpack_from("<i", posts[-1][1], 16)[0] == 500 and e.r32(KF) == 500, (posts, e.r32(KF)))
flags(play=1)
block()
kc = 0x2000 | lane(kk)["gen"] << 6 | kk
r_, knm = save(kc)
kraw = base64.urlsafe_b64decode(knm[2:].replace(b"'", b"") + b"=" * (-len(knm[2:].replace(b"'", b"")) % 4))
check(f"...saved: format 0x21 (a knob take; its events any int, a negative one included), {len(knm)} characters",
      knm[:2] == b"lv" and kraw[0] == 0x21, knm[:24])
k2, c2 = load_name(knm)
check("...loaded back: a knob take again, event for event", lane(k2)["loops"] == 4 and lane(k2)["take"] == 1 and
      ev_all(k2) == kev, (lane(k2)["loops"], ev_all(k2)[:3]))

# =====================================================================================================================
# the knob shows a knob take's value as every LIVE REC row does (ccvis.c: the setting + its scale x Amount x the lane's
# value, the pad page's cyan number): for Start / Length / Loop Start / Loop End the scale is the sample's frames, read by
# both sides in the pad's record (+ 0x20)
POSF = {0x5C: 0x120, 0x8F: 0xF8, 0x90: 0x104, 0x91: 0xFC, 0x92: 0x100}
OFFS = {0x5C: 0x288, 0x8F: 0x1B8, 0x90: 0x1EC, 0x91: 0x220, 0x92: 0x254}
CELL9 = APP_PADS + 2 * 0xF0 + 1 * 0x30                 # pad 9: row 2, column 1 (the engine's index 1 * 4 + 2)
SHOWN = 0x24075F00


def post_all():
    m = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1) & 0xFFFFFFFF, 24))
    t_ = struct.unpack_from("<I", m, 12)[0]
    if m[0] == 0x39 and struct.unpack_from("<I", m, 8)[0] == 0x0201 and t_ in POSF:
        uc.mem_write(PAD + POSF[t_], m[16:20])


def shown(t_, setting, frames_):
    """the number the knob draws in cyan: ccvis.c's ccv_heard for the pad's row (its top = the sample's frames)"""
    e.w32(SHOWN, frames_)
    r = call("ccv_heard", CELL9, 6 << 16 | t_, setting & 0xFFFFFFFF, SHOWN)
    return struct.unpack("<i", uc.mem_read(SHOWN, 4))[0] if r else None


e.stub(0x080518DC, post_all)
bad, n_eq, n_near = [], 0, 0
rs = random.Random(5)
for t_ in POSF:
    for fr in ((24000, 1234567, 6150000, (1 << 23) - 1) if t_ != 0x5C else (0,)):
        for amt in (1000, -1000, 370, -45):
            restore()
            lo, hi = (-24000, 24000) if t_ == 0x5C else (0, fr - (t_ != 0x90))
            hand = rs.randint(lo, hi)
            ints = [lo, hi, hand, max(lo, hand - 1), min(hi, hand + 1)] + [rs.randint(lo, hi) for _ in range(15)]
            rw = bytes([0x21]) + raw20(len(ints), [(i, v & 0xFFFFFFFF) for i, v in enumerate(ints)])[1:-2]
            rw += struct.pack("<H", sum(rw) & 0xFFFF)
            uc.mem_write(CELL9 + 0x20, struct.pack("<Q", fr))
            e.w32(PAD + POSF[t_], hand)
            param_at(PAD + OFFS[t_] + 4, obj(3))
            uc.mem_write(NAMEBUF, name_of(rw) + b"\0")
            fileop(0x22)
            block()
            c_ = call("lr_xml_code", NAMEBUF)
            mods(9, [(amt, c_, t_, 1)])
            fileop(5)
            gui()
            slot_cmd(t_, 1, c_, amt)
            fileop(None)
            got = []
            for i in range(len(ints)):
                block()
                got.append((e.r32(PAD + POSF[t_]), shown(t_, hand, fr)))
            if lane(c_ & 0x3F)["loops"] != 4 or [g[0] for g in got] != ints:
                bad.append(("the take's ints", hex(t_), fr, amt, got[:3], ints[:3]))
            for v, w in got:
                n_eq += w == v
                if w != v:
                    n_near += 1
                    bad.append((hex(t_), fr, amt, hand, v, w))
            flags(play=0)
            block()
            if shown(t_, hand, fr) is not None:
                bad.append(("stopped: the knob's own", hex(t_), fr, amt, shown(t_, hand, fr)))
            flags(play=1)
check(f"a knob take on Start / Length / Loop Start / Loop End (24,000 to 2^23 - 1 frames) and Pitch, Amount 100 %, -100 %, "
      f"37 %, -4.5 %: in every block the knob shows the int the take plays ({n_eq} blocks exactly, {n_near} not); stopped, its "
      f"setting", bad == [] and n_near == 0 and n_eq > 1000, bad[:4])
restore()
uc.mem_write(CELL9 + 0x20, struct.pack("<Q", 0))
del e.stubs[0x080518DC]

# =====================================================================================================================
# a pad pasted while its take plays, after a commit with no PLAY in between: the copy (a lane of its own, no clock yet: it
# starts from the take's own start) gives the original's value in every block
PAD2 = 0x2406A000
FP2 = PAD2 + 0x288 + 4
bad = []
for T_, wait in ((57, 7), (57, 0), (130, 200), (3, 1), (2, 3)):
    kl = fresh()
    block(n=3)
    flags(rec=1)
    block()
    for i in range(T_ - 1):
        if i % 5 == 0:
            wf(obj(0) + 4, 0.05 * (i % 11) - 0.2)
        block()
    flags(rec=0)
    block()
    gui()
    c_ = code_of(9, 0x5C, 1)[1]
    block(n=wait)
    pad_reset(PAD2, 0x0302)                            # pad 14: stock's PASTE copies the slot records and sends the setups
    wf(obj(2) + 4, 0.25)
    param_at(FP2, obj(2))
    mods(14, [(1000, c_, 0x5C, 1)])
    slot_cmd(0x5C, 1, c_, 1000, pad=PAD2)
    for i in range(20):
        gui()
    c14 = code_of(14, 0x5C, 1)[1]
    k14 = lane_by(14, 0x5C, 1)
    slot_cmd(0x5C, 1, c14, 1000, pad=PAD2)            # (the copy's own code: its setup, as stock's slot write sends it)
    if k14 is None or lane(k14)["take"] != 1 or c14 == c_:
        bad.append((T_, wait, "no copy", k14, hex(c14)))
        continue
    for i in range(3 * T_ + 5):
        block()
        if heard(FP2) != heard(FP) or lane(k14)["value"] != lane(kl)["value"] or not lane(k14)["ui"] & 1:
            bad.append((T_, wait, i, hex(heard(FP)), hex(heard(FP2)), lane(k14)["ui"]))
            break
check("a pad pasted after a commit, no PLAY in between (T 57, 130, 3 and 2 blocks, pasted 0..200 blocks after): the copy "
      "gives the original's value in every block over three turns of the take", bad == [], bad[:4])
bad = []
for wait in (0, 5, 130):                               # a take loaded while playing: it began where it was first played
    restore()
    mods(9, [])
    for i in range(16):
        gui()
    block(n=2)
    kl, c_ = load_name(name_of(raw20(97, [(i * 6, fbits(0.03 * i - 0.2)) for i in range(16)])))
    block(n=wait)
    pad_reset(PAD2, 0x0302)
    param_at(FP2, obj(2))
    mods(14, [(1000, c_, 0x5C, 1)])
    slot_cmd(0x5C, 1, c_, 1000, pad=PAD2)
    for i in range(20):
        gui()
    slot_cmd(0x5C, 1, code_of(14, 0x5C, 1)[1], 1000, pad=PAD2)
    k14 = lane_by(14, 0x5C, 1)
    same_v = 0
    for i in range(200):
        block()
        same_v += k14 is not None and lane(k14)["ui"] & 1 and lane(k14)["value"] == lane(kl)["value"]
    if same_v != 200:
        bad.append((wait, k14, same_v))
check("...and a pad pasted while a take loaded since the last PLAY plays (its start: where it was first played): the "
      "copy in step with it, every block", bad == [], bad)

# =====================================================================================================================
# a stale sequence pointer in the clock slots (backup SRAM outlives a restart): what it points at is read at its id word
# (+ 0x18) alone, and no clock comes from it
STALE = 0x24066000
reads = set()


def stale_at(c, ident):
    """clock slot c naming an object that looks like cell c's playing sequence but for its id"""
    seqs[c]["play"] = False                            # (the model stops writing the slot)
    uc.mem_write(STALE, bytes(uc.mem_read(seq_obj(c), 0x1000)))
    e.w32(STALE + 0xC20, STALE + 0xD00)
    e.w32(STALE + 0x18, ident)
    e.w32(CLK + 8 + 16 * c, STALE)


hr = uc.hook_add(UC_HOOK_MEM_READ, lambda u, acc, a, sz, v, d: reads.add(a - STALE), begin=STALE, end=STALE + 0xFFF)
uc.ctl_flush_tb()                                     # (code translated before the hook was there would skip it)
bad = []
for c in range(16):                                    # the check knows every cell's own sequence
    restore()
    make_seq(c, 64)
    block(n=3)
    pick_soft(9, 0x5C, 1)
    flags(rec=1)
    block()
    if (lre("mbind"), st("phase")) != (c, 2):
        bad.append((c, lre("mbind"), st("phase")))
check("a take's start finds the longest playing sequence whichever of the 16 cells it is in (its id: 0x10000 | row << 8 | "
      "column)", bad == [], bad)
bad = []
for c, ident in ((0, 0), (0, 0x10001), (0, 0x00000), (5, 0x10100), (5, 0x10101 ^ 0x100), (15, 0x0303), (15, 0x10302)):
    own = 0x10000 | (c >> 2) << 8 | (c & 3)
    assert ident != own
    # a take's start (place_note)
    restore()
    seqs[0]["play"] = False
    set_playing(0, False)
    make_seq(c, 16)
    block(n=3)
    pick_soft(9, 0x5C, 1)
    stale_at(c, ident)
    reads.clear()
    flags(rec=1)
    block()
    if lre("mbind") != 16 or st("phase") != 2 or reads != {0x18}:
        bad.append(("the take's start", c, hex(ident), lre("mbind"), sorted(hex(x) for x in reads)[:5]))
    # the start aligned to the sequence (seq_place, lre.sync 1): its sequence is not there, so the take starts at once
    wf(obj(0) + 4, 0.4)
    block(n=5)
    flags(rec=0)
    block()
    kl = lane_by(9, 0x5C, 1)
    uc.mem_write(lane_addr(kl) + 37, bytes([c]))       # (the take's sequence: cell c, its place 0.9 of the loop)
    uc.mem_write(lane_addr(kl) + 38, struct.pack("<H", 59000))
    uc.mem_write(G + 23, b"\1")
    flags(play=0)
    block(n=2)
    reads.clear()
    flags(play=1)
    block()
    if not lane(kl)["ui"] & 1 or lle(kl, "anchor") != blk() or reads != {0x18}:
        bad.append(("the aligned start", c, hex(ident), lane(kl)["ui"], sorted(hex(x) for x in reads)[:5]))
    uc.mem_write(G + 23, b"\0")
    # a 2.6 take's clock (clk_now)
    restore()
    make_seq(c, 16)
    wf(obj(0) + 4, 0.25)
    kx, cx = load_name(name_of(raw10(1, c, L960, 0, [(0, fbits(0.5)), (120, fbits(0.75))])))
    block(n=2)
    before = lane(kx)["ui"] & 1
    stale_at(c, ident)
    reads.clear()
    block(n=3)
    during = (lane(kx)["ui"] & 1, heard(FP) == fbits(0.25))
    rd = set(reads)
    seqs[c]["play"] = True                             # its own sequence back: it plays again
    clk_write(c)
    block(n=2)
    if (before, during, lane(kx)["ui"] & 1) != (1, (0, True), 1) or rd != {0x18}:
        bad.append(("a 2.6 take's clock", c, hex(ident), before, during, lane(kx)["ui"], sorted(hex(x) for x in rd)[:5]))
uc.hook_del(hr)
check("a clock slot naming an object that is not its cell's sequence (another cell's id, none): read at + 0x18 alone; the "
      "take's start takes the bar, a start aligned to it is at once, a 2.6 take on it leaves the knob alone and plays "
      "again once its sequence is back", bad == [], bad[:4])
restore()

print(f"{fails} failed" if fails else "all passed")
sys.exit(1 if fails else 0)
