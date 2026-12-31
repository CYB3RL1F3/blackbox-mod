"""The Pads screen's playing state for Oscillator and Wavetable pads (wt_play.h, wt_voice.c wt_voice_read,
src/padcolour/padcol_draw.c padcol_status_b2), under Unicorn, on the BOOTED image.

Stock lights a Pads cell from the engine's per-sample status table (FUN_0809a96c -> FUN_0804c9d8, fed by the voices'
message 0x4a with their source's handle); a note of ours has no sample (its fake source's handle 0x240 is skipped, an
empty pad's handle is 0xffff), so before this the cell stayed idle (-100) while the note sounded, whoever played it.

What runs real: the boot of test_bootmem.py (its Boot class, taken from that file), a project saved by savexml and loaded
through the real loader FUN_08096ad8, the app's message handler FUN_080a1718 for the pads' Mode / Color / Decay / Launch
rows (stock's set handler behind chop_set, the engine sent what the app sends it), the notes as each source sends them -
THE SEQUENCER's message 0x11 / 0x12 to the pad's queue through the engine's router FUN_0805f460 (as the sequence player
does at 0x0805cf68), and the app's note-on / note-off FUN_0804c61c / FUN_0804c5d4 (pad, Keys, MIDI, Live Mode) - and
THE AUDIO TASK'S BLOCK FUN_0804cb1c, whole (the engine's queues, the pads' voice start FUN_08058548, the render through
wt_voice_read, stock's envelope and its voice ends). After every 6 blocks (a GUI frame's worth) each pad's status is
taken as the Pads tick takes it: stock's FUN_0809a96c, then the tick's own status call (the target of bl @0x080b47d0:
padcol_status -> padcol_status_b2) on a Pads cell built by stock's constructor FUN_080a4a0c.
Checked:
  - a coloured Wavetable pad played by the sequencer: stock's status is idle throughout (the cause), and the cell shows it
    playing exactly in the frames whose last two blocks rendered the note, idle from the frame its voice is gone on; the
    cell is redrawn whole as it starts and as it stops (its fill changes shade)
  - an Auto (no colour) Oscillator pad, Gate, Hold, played by the app's note-on: playing until the note-off's release
    (stock's envelope) ends the voice, then idle; never redrawn whole (Auto)
  - Poly 4: two sequencer notes on one Wavetable pad, the second begun while the first sounds: playing until the last ends
  - every other pad (a Sample pad among them) and every status stock gives (-200, -100, 0, 500, 1099, 1100): the cell
    gets stock's status, as stock's own setter FUN_080a4f38 sets it, byte for byte; a sounding pad's too, except idle
  - block by block, the Wavetable pad's note ending while the Oscillator pad's still sounds: each cell lit in every block
    its pad's note was heard in, dark two blocks after, and in the block after only if no note of ours was heard in it
NOT run: the GUI loop's drawing (the scratch rig seqrepro.py renders the Pads screen through it), Toggle and Hold in
Trigger (they end through the same reader: test_wtvoice.py / test_oscvoice.py), the M7's timing.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, \
    UC_ARM_REG_SP

_src = open("tests/whole/test_bootmem.py").read()
BM = {"__name__": "test_bootmem_harness", "__file__": __file__}
exec(compile(_src[:re.search(r"^# -+ the boots$", _src, re.M).start()], "tests/whole/test_bootmem.py", "exec"), BM)
RET = BM["RET"]

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


b = BM["Boot"](BM["IMAGE"])
check("the image boots (reset, main, the GUI task's init)", b.boot(), b.crashes)
e, uc = b.e, b.uc
img = open(BM["IMAGE"], "rb").read()
a1, a2, a3 = (e.r32(BM["DISK_OBJ"] + o) & 0xFFFFFFFF for o in (0x2B0, 0x2B4, 0x2BC))
path = BM["SCRATCH"] + 0x100
uc.mem_write(path, BM["PRESET"] + b"\0")
DSP, GSP = b.task_stack(BM["DISK_TASK"]), b.task_stack(BM["GUI_TASK"])
b.written = []
ok = b.run(e.sym["savexml"], RET, DSP, 2_000_000_000, "save", (path, a1, a2, a3))
xml = b"".join(b.written).decode().replace('<cell row="0" column="0" layer="0" filename="" type="samtempl">',
                                           '<cell row="0" column="0" layer="0" filename="\\\\Kit\\\\s0.wav" type="sample">')
b.file = xml.encode()
ok = ok and b.run(BM["LOADER"], RET, DSP, 3_000_000_000, "load", (path, a1, a2, a3))
check("a project saved by savexml (a sample on pad (0,0)) loads through the real loader", ok, b.crashes)

APP, ENGINE = 0x24020088, 0x2400A9C0
EST = e.r32(ENGINE + 0x9A74) & 0xFFFFFFFF                      # the engine (FUN_0804c9d8's [0x2400a9c0 + 0x9a74])
OUT = 0x71000000
uc.mem_map(OUT, 0x80000)
CELLS, VIEW, REF, MSG = OUT + 0x60000, OUT + 0x5F000, OUT + 0x5E000, OUT + 0x5E100
ATOP = b.task_stack(0x08043E65)                                # the audio task's stack top
P_MODE, P_COLOR, P_DECAY, P_LAUNCH, P_POLY = 0x8B, 0x181, 0x163, 0x93, 0xA0
POS_OSC, POS_WT, HOLD, POLY4 = 7, 8, 24, 2


def bl_target(a):
    h1, h2 = struct.unpack_from("<HH", img, a - 0x08040000)
    s = (h1 >> 10) & 1
    i1, i2 = 1 - (((h2 >> 13) & 1) ^ s), 1 - (((h2 >> 11) & 1) ^ s)
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return a + 4 + (imm - (1 << 25) if s else imm)


TICK_SET = bl_target(0x080B47D0)                               # the Pads tick's status call (padcol_status)
check("the Pads tick's status call is CYBERBOX's padcol_status", TICK_SET == e.sym["padcol_status"] & ~1, hex(TICK_SET))

DLY = {"stop": False}


def _delay():                                                  # HAL delay 0x08077958: the GUI waits on an engine ring
    e.ret(0)
    DLY["stop"] = True
    uc.emu_stop()


def call(fn, *args, sp=None):
    """a call on the GUI task's stack; its waits on the engine's rings let the audio task run a block"""
    regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
    stack = args[4:]
    sp = (sp or GSP) - 0x200
    for i, v in enumerate(stack):
        e.w32(sp + 4 * i, v)
    for r, v in zip(regs, args[:4]):
        uc.reg_write(r, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    e.stubs[0x08077958] = _delay
    pc = (e.sym[fn] if isinstance(fn, str) else fn) | 1
    try:
        for _ in range(2000):
            DLY["stop"] = False
            uc.emu_start(pc, RET, count=400_000_000)
            if uc.reg_read(UC_ARM_REG_PC) == RET or not DLY["stop"]:
                break
            ctx = uc.context_save()
            pc = uc.reg_read(UC_ARM_REG_PC) | 1
            block()
            uc.context_restore(ctx)
    finally:
        del e.stubs[0x08077958]
    assert uc.reg_read(UC_ARM_REG_PC) == RET, hex(uc.reg_read(UC_ARM_REG_PC))
    return uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF


reads = {"n": 0, "pads": set()}


def at_read(u, a, s, _):
    reads["n"] += 1
    reads["pads"].add(e.r32(u.reg_read(UC_ARM_REG_R1) + 0x18) & 0xFFFF)   # (area, rate in s0, pad, ...)


uc.hook_add(UC_HOOK_CODE, at_read, begin=e.sym["wt_voice_read"] & ~1, end=e.sym["wt_voice_read"] & ~1)


def block():
    saved = uc.context_save()
    reads["pads"] = set()
    okb = b.run(0x0804CB1C, RET, ATOP - 0x40, 800_000_000, "block", (ENGINE, OUT, OUT + 0x10000, 128 * 4))
    uc.context_restore(saved)
    assert okb, b.crashes[-2:]
    return reads["pads"]


def app_set(cell, pid, value):                                 # app message 0x6e, as the pad view's rows post it
    uc.mem_write(MSG, struct.pack("<HHIHHiiI", 0x6E, 0, 0x080CFBA4, cell, 0, pid, value, 0))
    return call(0x080A1718, APP, MSG)


def seq_note(pad_id, note, kind=0x11, vel=100):                # the sequence player's note (0x11) / note-off (0x12)
    uc.mem_write(MSG + 0x40, bytes([kind]) + bytes(3) + struct.pack("<IIII", 0, pad_id, note, vel) + bytes(4))
    call(0x0805F460, EST + 0x128E0, MSG + 0x40, pad_id)


def app_note(pad_id, note, on=True):                           # the app's note-on / -off (pads, Keys, MIDI, Live Mode)
    call(0x0804C61C if on else 0x0804C5D4, ENGINE, pad_id, note, 100 if on else 0, 0)


# a Pads cell per pad, as stock's constructor builds it, its parent a Pads view (vtable 0x080f0e50)
e.w32(VIEW, 0x080F0E50)
for k in range(16):
    c = CELLS + k * 0x200
    call(0x080A4A0C, c)
    e.w32(c + 0x2C, VIEW)
    uc.mem_write(c + 0x38, struct.pack("<H", (k // 4) << 4 | k % 4))
    uc.mem_write(c + 0x190, struct.pack("<i", -100))


def stock_status(cell_id):
    uc.mem_write(REF, struct.pack("<IHH", 0x080EAF38, cell_id, 0))
    call(0x0809A96C, REF + 0x10, APP, REF)
    return struct.unpack("<i", bytes(uc.mem_read(REF + 0x18, 4)))[0]


def tick():
    """the Pads tick's work for each pad: stock's status, its status call on the cell -> {cell id: (stock, shown, full)}"""
    res = {}
    for k in range(16):
        cid, c = (k // 4) << 4 | k % 4, CELLS + k * 0x200
        st = stock_status(cid)
        uc.mem_write(c + 0x17C, b"\0")
        call(TICK_SET, c, st)
        res[cid] = (st, struct.unpack("<i", bytes(uc.mem_read(c + 0x190, 4)))[0], e.r8(c + 0x17C))
    return res


def frames(n, sounding_pad):
    """n GUI frames of 6 audio blocks: per frame (the pad rendered in either of the last two blocks, the tick's answer)"""
    out = []
    for _ in range(n):
        last = []
        for _ in range(6):
            last.append(sounding_pad in block())
        out.append((last[-1] or last[-2], tick()))
    return out


def playing(v):
    return 0 <= v < 1100


def agrees(rows, cid):
    return [i for i, (snd, t) in enumerate(rows) if snd != playing(t[cid][1])]


# ---- the pads: (0,1) Wavetable, coloured, Poly 4; (1,2) Oscillator, Auto, Gate, Hold; (0,0) a Sample pad ----
for cell, rows in ((0x01, ((P_MODE, POS_WT), (P_COLOR, 5), (P_DECAY, 3), (P_POLY, POLY4))),
                   (0x12, ((P_MODE, POS_OSC), (P_DECAY, HOLD), (P_LAUNCH, 1)))):
    for pid, v in rows:
        app_set(cell, pid, v)
for _ in range(4):
    block()
idle = tick()
check("before any note: every cell idle, as stock says", all(v[0] == v[1] == -100 for v in idle.values()), idle)

# ---- 1. the sequencer, a coloured Wavetable pad ----
seq_note(0x0001, 60)
r1 = frames(40, 0x0001)
on = [i for i, (snd, _) in enumerate(r1) if snd]
check(f"the sequencer's note on the Wavetable pad sounds, then its voice ends (frames {on[:1]}..{on[-1:]})",
      on and on[0] == 0 and on[-1] < 39 and on == list(range(len(on))), on)
check("...stock's own status stays idle all along (the cause: no sample of its own)",
      all(t[0x01][0] == -100 for _, t in r1), [t[0x01][0] for _, t in r1][:6])
check("...the cell shows it playing exactly while it sounds, idle from the frame its voice is gone on",
      not agrees(r1, 0x01), agrees(r1, 0x01))
full = [i for i, (_, t) in enumerate(r1) if t[0x01][2]]
check("...a coloured pad is redrawn whole as it starts and as it stops (its shade), and only then",
      full == [0, len(on)], full)

# ---- 2. the app's note-on: an Auto Oscillator pad in Gate, Hold ----
app_note(0x0102, 64)
r2 = frames(8, 0x0102)
app_note(0x0102, 64, on=False)
r2 += frames(30, 0x0102)
on2 = [i for i, (snd, _) in enumerate(r2) if snd]
check(f"the app's note on the Oscillator pad (Gate, Hold) sounds until its note-off's release ends it (frames "
      f"{on2[:1]}..{on2[-1:]}, note-off after frame 7)", on2 and on2[0] == 0 and 7 <= on2[-1] < 37 and
      on2 == list(range(len(on2))), on2)
check("...the cell shows it playing exactly while it sounds", not agrees(r2, 0x12), agrees(r2, 0x12))
check("...an Auto pad is never redrawn whole for it", not any(t[0x12][2] for _, t in r2))

# ---- 3. Poly 4: a second sequencer note while the first sounds ----
seq_note(0x0001, 60)
r3 = frames(12, 0x0001)
seq_note(0x0001, 67)
r3 += frames(40, 0x0001)
on3 = [i for i, (snd, _) in enumerate(r3) if snd]
check(f"two notes on the Wavetable pad, the second begun at frame 12: it sounds through both (frames {on3[:1]}..{on3[-1:]})",
      on3 == list(range(len(on3))) and len(on3) > len(on) + 6 and on3[-1] < len(r3) - 1, on3)
check("...the cell playing exactly while either sounds", not agrees(r3, 0x01), agrees(r3, 0x01))

# ---- 4. everything else is stock's: other pads, other statuses ----
others = [(i, cid) for rows in (r1, r2, r3) for i, (_, t) in enumerate(rows) for cid in t
          if cid not in (0x01, 0x12) and t[cid][0] != t[cid][1]]
check("every other pad (the Sample pad (0,0) among them) gets stock's status in every frame", not others, others[:4])
seq_note(0x0001, 60)
for _ in range(2):
    block()
ref = CELLS + 0x2000
bad = []
for cid, k in ((0x00, 0), (0x01, 1)):
    for old in (-200, -100, 0, 500, 1099, 1100):
        for new in (-200, -100, 0, 500, 1099, 1100):
            got = []
            for fn in (TICK_SET, 0x080A4F38):
                uc.mem_write(ref, bytes(uc.mem_read(CELLS + k * 0x200, 0x200)))
                uc.mem_write(ref + 0x190, struct.pack("<i", old))
                uc.mem_write(ref + 0x17C, b"\0\0")
                call(fn, ref, new)
                got.append(bytes(uc.mem_read(ref, 0x200)))
            want_same = not (cid == 0x01 and new == -100)
            st = struct.unpack("<i", got[0][0x190:0x194])[0]
            if want_same and got[0][:0x17C] + got[0][0x17D:] != got[1][:0x17C] + got[1][0x17D:]:
                bad.append((cid, old, new, "differs from stock"))
            if not want_same and st != 0:
                bad.append((cid, old, new, st))
check("the status call on every (old, new) status of stock's: the Sample pad's cell exactly as stock's setter leaves "
      "it, the sounding Wavetable pad's too except idle, which shows playing", not bad, bad[:6])

# ---- 5. block by block, two pads: one pad's note ends while the other's still sounds ----
heard = {"pads": set()}


def at_heard(u, a, s, _):                                      # a read that is not the silent-for-good one (VOICE_STAGE
    pad, v = u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2)   # 3 at level 0, Sustain 0: wt_voice_read ends it)
    lv = struct.unpack("<ff", bytes(uc.mem_read(v + 0x44, 8)))
    if not (e.r8(v + 0x2C) == 3 and lv == (0.0, 0.0) and struct.unpack("<f", bytes(uc.mem_read(pad + 0x384, 4)))[0] == 0):
        heard["pads"].add(e.r32(pad + 0x18) & 0xFFFF)


uc.hook_add(UC_HOOK_CODE, at_heard, begin=e.sym["wt_voice_read"] & ~1, end=e.sym["wt_voice_read"] & ~1)
for _ in range(400):                                           # section 4's note gone
    if 0x0001 not in block():
        break
app_note(0x0102, 64)                                           # the Oscillator pad: Gate, Hold, until its note-off
block()
seq_note(0x0001, 60)                                           # the Wavetable pad: ends on its own meanwhile
hist, bad, inner, off = [], [], [0], None
for i in range(900):
    heard["pads"] = set()
    block()
    hist.append(set(heard["pads"]))
    for pid, k in ((0x0001, 1), (0x0102, 6), (0x0000, 0)):
        c = CELLS + k * 0x200
        call(TICK_SET, c, -100)
        want = pid in hist[-1] or (len(hist) > 1 and pid in hist[-2] and not hist[-1])   # (wt_play.h: one mark set,
        # the newest block's that had a note of ours)
        if playing(struct.unpack("<i", bytes(uc.mem_read(c + 0x190, 4)))[0]) != want:
            bad.append((i, hex(pid), want))
    wt = [j for j, h in enumerate(hist) if 0x0001 in h]
    if off is None and wt and wt[-1] < i - 3:
        off = i
        app_note(0x0102, 64, on=False)
    if off is not None and not hist[-1] and not hist[-2]:
        break
osc = [j for j, h in enumerate(hist) if 0x0102 in h]
check(f"block by block: the Wavetable note (blocks {wt[:1]}..{wt[-1:]}) ends while the Oscillator note sounds (to block "
      f"{osc[-1:]}, note-off at {off}); each cell lit exactly in the blocks its pad's note sounded, and in the one "
      f"after only if no note of ours sounded in it",
      wt and osc and wt[-1] + 2 < off < osc[-1] and not bad, bad[:6])

print(f"{fails} failed" if fails else "all passed")
raise SystemExit(1 if fails else 0)
