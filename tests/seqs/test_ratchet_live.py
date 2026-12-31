"""Ratchets, live edits (2.6): the TR knob turned into, between and out of ratchets while the sequence plays never stops,
cuts or restarts a sound; the new count applies the next time the step plays (a ratchet already sounding finishes
with its count). src/stepmod/stepmod.c rt_knob, src/seqs/ratchet_play.c.

Real firmware runs (fwrig.Sim through test_stepmod.py's Unit: a real boot, bank 2 live, the GUI / audio / disk tasks,
the Piano Roll's own knob message slot, the sequencer tick FUN_0805d8c4 -> seq_play -> rt_play_b2 -> the player).
One sequence (cell 1/1) of 4 notes, one a step, 4 steps of 1/16 at 240 BPM, set playing on its grid (test_ratchet.py's
start; the rig holds the transport: the engine's broadcasts are logged, not sent); its note on step 2 selected. For
PADS, KEYS and MIDI, a run with no knob turn (the reference) and a run with five turns on that note:
  block  55 TR -1 (x2) while the note itself sounds (plain), 78 TR -1 (x4) while the next note sounds,
  block 136 TR +1 (x2) just before the step's next start, 239 TR -2 (x8) while its x2 sounds,
  block 330 TR +3 (x1) while its x8 sounds.
Checked against the reference: no 0x32 (stop) or any other extra broadcast; the sequence's flags (+0x30, +0x51,
+0x58, +0x60), loop start, list index and playing pattern block for block; until the note's next start, everything
(audio, note-ons / -offs, queue messages, the active-note table) block for block; the other three notes' note-ons /
-offs over the whole run; no note-off from anywhere but the player and stock's end-of-note loop (the reference's own
callers); the edited note's note-ons per pass 1, 2, 2, 8, 1 (each pass the count it had at its start); MIDI: the
note-ons / -offs (0x50 / 0x51) of every key balanced, never two on at once.
NOT run: the glass, the unit's real transport and clock, MIDI on the wire.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import collections
import hashlib
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

src = open("tests/stepmod/test_stepmod.py").read()
g = {"__name__": "rt_live", "__file__": __file__}
exec(compile(src[:src.index("# ======================================================================================= bank 2 live")],
             "test_stepmod_head", "exec"), g)
Unit, fwrig = g["Unit"], g["fwrig"]

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   {detail}"))
    if not ok:
        fails += 1


have = "rt_knob" in open("src/stepmod/stepmod.c").read()
check("the ratchet knob is in this tree (stepmod.c rt_knob)", have)
if not have:
    sys.exit(1)

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
NOTE_ON, NOTE_OFF, POST = 0x0805CEF4, 0x0805D070, 0x0804F504
PLAYER_OFF = 0x0805D302                  # the player's own note-off (a note of the same voice cut before it plays again)
CLOCK, SETTINGS, E_Q = 0x24037038, APP + 0x8C90, 0x24049918
R_LIST, R_COUNT, R_SELI = 0xA094, 0xA894, 0xA088
NB, BPM, SEL, LOOP = 430, 240, 1, 4 * 240
EDITS = {55: -1, 78: -1, 136: 1, 239: -2, 330: 3}
PASSES = [1, 2, 2, 8, 1]


def run(mode, edits):
    u = Unit(True)
    e, uc, s = u.e, u.uc, u.s
    log, stops = [], []

    def blk():
        return s.blocks

    def on_on(uu, a, sz, d):
        sp = uu.reg_read(UC_ARM_REG_SP)
        log.append(("on", blk(), uu.reg_read(UC_ARM_REG_R1), uu.reg_read(UC_ARM_REG_R2), uu.reg_read(UC_ARM_REG_R3),
                    e.r32(sp) & 0xFFFF))

    def on_off(uu, a, sz, d):
        log.append(("off", blk(), uu.reg_read(UC_ARM_REG_R1), uu.reg_read(UC_ARM_REG_R2),
                    uu.reg_read(UC_ARM_REG_R3) & 0xFFFF, uu.reg_read(UC_ARM_REG_LR) & ~1))

    def on_post(uu, a, sz, d):
        if s.b.stage == "audio":
            m = bytes(uu.mem_read(uu.reg_read(UC_ARM_REG_R1), 24))
            log.append(("post", blk(), (uu.reg_read(UC_ARM_REG_R0) - E_Q) & 0xFFFFFFFF, m.hex()))

    uc.hook_add(UC_HOOK_CODE, on_on, begin=NOTE_ON, end=NOTE_ON)
    uc.hook_add(UC_HOOK_CODE, on_off, begin=NOTE_OFF, end=NOTE_OFF)
    uc.hook_add(UC_HOOK_CODE, on_post, begin=POST, end=POST)

    def bcast():
        t = e.r8(e.arg(1))
        log.append(("bcast", blk(), t))
        if t == 0x32:
            stops.append(blk())
        e.ret()                                   # logged, not sent: the rig holds the transport
    e.stubs[0x0805F410] = bcast
    uc.ctl_flush_tb()

    rc = (0, 0)
    u.switch(*rc, mode)
    lst = u.store(*rc) + 0x18
    u.tcall(0x0809FA50, APP, u.ref(*rc), 0x86, 4, 0)
    u.steps(3)
    u.open_roll(*rc)
    bx = u.box()
    for k in range(4):
        x, y = bx[0] + int((k + 0.5) * bx[2] / 4), 40 + 23 * k
        u.touch(4, x, y)
        u.touch(6, x, y)
        u.steps(6)
    pool = e.r32(e.r32(lst + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
    evs = []
    for k in range(e.r32(lst + 4)):
        h = e.r16((e.r32(lst) & 0xFFFFFFFF) + 2 * k) & 0x3FFF
        evs.append(struct.unpack("<BBHIIIHHI", bytes(uc.mem_read(pool + 0x18 * h, 0x18))))
    target = sorted(evs, key=lambda x: x[3])[SEL][5]

    def selected():
        r = u.roll
        i = e.r32(r + R_SELI)
        if not 0 <= i < e.r32(r + R_COUNT):
            return None
        return e.r32(r + (e.r32(r + R_LIST + 4 * i) & 0xFFFFFFFF) * 0x50 + 0x34 + 0x48) & 0xFFFFFFFF

    uc.mem_write(SCRATCH + 0x700, struct.pack("<HHIHHiii", 0x66, 0, 0x080CFBA4, 0x100, 0, 0, 0, 0))
    u.tcall(0x080B5758, APP + 0x30, SCRATCH + 0x700)
    u.steps(3)
    for _ in range(40):
        if selected() == target:
            break
        u.knob(0, 400)
        u.steps(1)
    sel_ok = selected() == target
    u.tcall(0x0804C59C, 0x2400A9C0, 0x10400, 0x84, BPM, 0, 0)
    u.steps(2)
    q = u.seqs[rc]
    pat = q + 0x320
    uc.mem_write(q + 0x58, b"\1"); uc.mem_write(q + 0x30, b"\1"); uc.mem_write(q + 0x60, b"\0"); uc.mem_write(q + 0x51, b"\1")
    uc.mem_write(q + 0xC20, struct.pack("<I", pat))
    uc.mem_write(CLOCK + 0x148, struct.pack("<f", 0.5))
    s.setting(SETTINGS, 0x145, 0)
    assert s.audio_block()
    uc.mem_write(CLOCK + 8, struct.pack("<qq", 0, struct.unpack("<q", uc.mem_read(CLOCK, 8))[0]))

    def tick_now():
        now = struct.unpack("<q", uc.mem_read(CLOCK, 8))[0]
        s.call(0x08069C94, 0x24063F00, CLOCK, now & 0xFFFFFFFF, now >> 32, on="audio")
        return struct.unpack("<q", uc.mem_read(0x24063F00, 8))[0]

    uc.mem_write(pat + 0x38, struct.pack("<q", tick_now() + 200)); uc.mem_write(pat + 0x14, b"\0\0\0\0")
    log.clear()
    snaps, words = [], []
    for i in range(NB):
        if i in edits:
            log.append(("knob", blk(), edits[i]))
            for _ in range(abs(edits[i])):
                u.knob(2, 400 if edits[i] > 0 else -400)
        base = struct.unpack("<q", uc.mem_read(pat + 0x38, 8))[0]
        if tick_now() >= base + LOOP:                     # the loop comes round (the rig's tick does not wrap itself)
            uc.mem_write(pat + 0x38, struct.pack("<q", base + LOOP)); uc.mem_write(pat + 0x14, b"\0\0\0\0")
        assert s.audio_block(), s.b.crashes
        t = bytes(uc.mem_read(q + 0x70, 32 * 16))
        snaps.append((bytes(uc.mem_read(q + 0x30, 1) + uc.mem_read(q + 0x51, 1) + uc.mem_read(q + 0x58, 1)
                            + uc.mem_read(q + 0x60, 1)).hex(), struct.unpack("<q", uc.mem_read(pat + 0x38, 8))[0],
                      e.r32(pat + 0x14), e.r32(q + 0xC20) & 0xFFFFFFFF == pat, hashlib.sha1(s.out()).hexdigest()[:16],
                      tuple(t[k:k + 16].hex() for k in range(0, len(t), 16) if t[k])))
        w = None
        for k in range(e.r32(lst + 4)):
            h = e.r16((e.r32(lst) & 0xFFFFFFFF) + 2 * k) & 0x3FFF
            b = bytes(uc.mem_read(pool + 0x18 * h, 0x18))
            if struct.unpack_from("<I", b, 0xC)[0] == target:
                w = struct.unpack_from("<I", b, 0x14)[0]
        words.append(w)
        assert s.disk_step(), s.b.crashes
        if i % 4 == 0:
            assert s.gui_frame(), s.b.crashes
    return dict(log=log, stops=stops, snaps=snaps, words=words, sel_ok=sel_ok, evs=evs)


def groups(blocks, gap=30):
    out = []
    for b in blocks:
        if out and b - out[-1][-1] <= gap:
            out[-1].append(b)
        else:
            out.append([b])
    return out


for mode, nm in ((1, "KEYS"), (0, "PADS"), (2, "MIDI")):
    A = run(mode, {})
    B = run(mode, EDITS)
    check(f"{nm}: 4 notes one a step, the note on step 2 selected in both runs", A["sel_ok"] and B["sel_ok"]
          and len(A["evs"]) == 4, (A["sel_ok"], B["sel_ok"], A["evs"]))
    check(f"{nm}: the knob's words: x1 -> x2 -> x4 -> x2 -> x8 -> x1 at the turns, x1 throughout with no turn",
          set(A["words"]) == {0} and [B["words"][i] for i in (54, 55, 78, 136, 239, 330, NB - 1)] == [0, 2, 4, 2, 8, 0, 0],
          [B["words"][i] for i in (54, 55, 78, 136, 239, 330, NB - 1)])
    bc = lambda d: [x for x in d["log"] if x[0] == "bcast"]
    check(f"{nm}: no stop (0x32) and no other broadcast beyond the reference's ({len(bc(B))} / {len(bc(A))})",
          not B["stops"] and [x[2] for x in bc(B)] == [x[2] for x in bc(A)], (B["stops"], bc(B)[:5], bc(A)[:5]))
    fl = [k for k in range(NB) if A["snaps"][k][:4] != B["snaps"][k][:4]]
    check(f"{nm}: the sequence's flags, loop start, list index and playing pattern those of the reference, every block",
          not fl, (fl[:3], [(A["snaps"][k][:4], B["snaps"][k][:4]) for k in fl[:2]]))
    # the edited note: its key is the reference's second note-on (step 2's)
    ons_a = [x for x in A["log"] if x[0] == "on"]
    key = (ons_a[1][2], ons_a[1][5])
    mine = [x for x in B["log"] if x[0] == "on" and (x[2], x[5]) == key]
    passes = groups([x[1] for x in mine])
    ed0 = [x[1] for x in B["log"] if x[0] == "knob"][0]       # the Sim's block count at the first turn (run block 55)
    nxt = [p[0] for p in passes if p[0] > ed0]
    until = nxt[0] if nxt else NB
    na = [x for x in A["log"] if x[1] < until and x[0] != "bcast"]
    nb = [x for x in B["log"] if x[1] < until and x[0] not in ("bcast", "knob")]
    off0 = ed0 - 55
    sn = [k for k in range(until - off0) if A["snaps"][k] != B["snaps"][k]]
    check(f"{nm}: from the first turn (mid-note) to the note's next start ({until - ed0} blocks): audio, note-ons / "
          f"-offs, queue messages and the active-note table those of the reference, block for block",
          na == nb and not sn and until - ed0 > 40, (len(na), len(nb), sn[:3]))
    oth = lambda d: [x[:-1] if x[0] == "off" else x for x in d["log"] if x[0] in ("on", "off") and (x[2], x[5 if x[0] == "on" else 4]) != key]
    ob, oa = oth(B), oth(A)
    check(f"{nm}: the other three notes' note-ons / -offs those of the reference over the whole run ({len(oa)})",
          oa == ob and len(oa) > 20, (len(oa), len(ob), next((k for k in range(min(len(oa), len(ob))) if oa[k] != ob[k]), None)))
    callers_a = {x[5] for x in A["log"] if x[0] == "off"}
    callers_b = {x[5] for x in B["log"] if x[0] == "off"}
    check(f"{nm}: every note-off from the player or the end-of-note loop ({sorted(map(hex, callers_b))}; the "
          f"reference's {sorted(map(hex, callers_a))})", callers_b <= callers_a | {PLAYER_OFF}, (callers_a, callers_b))
    check(f"{nm}: the edited note's note-ons per pass {[len(p) for p in passes]} (each pass the count at its start: "
          f"{PASSES})", [len(p) for p in passes] == PASSES, passes)
    if mode == 2:
        bal, worst, neg = collections.Counter(), 0, False
        for x in B["log"]:
            if x[0] == "post" and int(x[3][:2], 16) in (0x50, 0x51):
                k = x[3][32:40]
                bal[k] += 1 if int(x[3][:2], 16) == 0x50 else -1
                worst, neg = max(worst, bal[k]), neg or bal[k] < 0
        check(f"MIDI: note-ons / -offs balanced per key (end {dict(bal)}), never two on at once",
              bal and all(v in (0, 1) for v in bal.values()) and worst <= 1 and not neg, (dict(bal), worst, neg))

print(f"\n{'all passed' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
