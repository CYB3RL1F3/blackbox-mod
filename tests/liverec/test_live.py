"""Live mode (upstream pull request #31; live.c, live_thunk.S, live_b2.c) under Unicorn.

Real firmware runs for: nothing but the patched call site's bytes, the Tools MIDI page table (checked as bytes) and the
stock image's own call site, which is JOEBOX 2's too (JOEBOX 2 never patched 0x0804cbf0): the parser's bus post
`bl FUN_080518dc`. So JOEBOX 2 posts every note on / note off / poly pressure exactly as the parser built it, once; that
list is what every Live-Mode-Off sequence here is compared with.
Run from the cave and bank 2: live_post (the hook, bank 1, live_thunk.S) and live_post_b2 (bank 2), live_register,
live_defaults. Stubbed: the engine bus post (recorded), the global settings read (Live Mode, MIDI Seq: the hook's quick
look asks stock's get; bank 2 reads the store itself, so the same two settings are also kept in a real store, at a
booted unit's places, 0x79 the 4th and 0x1f0 the 47th of 82 entries), the list registration.
NOT run here: the MIDI parser feeding live_post and the bus distributor after it, so "the pad sounds at the key's pitch
and velocity" and "the Live Mode row shows on Tools > MIDI" are hardware checks. The auditors' whole-firmware runs of
the same sequences through the real parser (FUN_0804cb1c) against the JOEBOX 2 build are out of this suite (they need
a full boot and a project load); the sequences below are theirs.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP

from emu import Emu
sys.path.insert(0, "patches")
from thumb import bl  # noqa: E402

OUT = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
STOCK = "firmware/BLACKBOX-3.1.9.bin"
e = Emu(OUT, "out/cave.elf")
e.uc.mem_map(0x38800000, 0x1000)              # backup SRAM: the held-note state
e.uc.mem_map(0x58020000, 0x10000)             # RCC / PWR: bkp_enable switches the backup SRAM on
RCC_AHB4ENR = 0x580244E0

APP, ENGINE, EV, STATE = 0x24020088, 0x2400A9C0, 0x24069000, 0x38800AA0
TAG = 0x32564C00                               # live.h LIVE_MAGIC: the tag over the held notes' channel byte
LIV1 = 0x4C495631                              # the first layout's magic ("LIV1"), as a CYBERBOX beta left it
settings = {0x1F0: 0, 0x79: 16}               # Live Mode Off, MIDI Seq = Ch 16 (the user's keyboard)
fails = 0


def check(cond, what):
    global fails
    if not cond:
        fails += 1
        print("FAIL", what)


def post():
    t, a, note, vel, keyed, tag = struct.unpack("<B7xIIIHH", bytes(e.uc.mem_read(e.arg(1), 24)))
    e.calls.append((t, a, note, vel, keyed))


def get_setting():
    e.uc.reg_write(UC_ARM_REG_R0, settings.get(e.arg(1), 0))


e.stub(0x080518DC, post)
e.stub(0x08093E9C, get_setting)

# the global settings store as stock lays it out ({vt, entries, type, -, count, cap}; entries {u16 id, -, i32 value}),
# written from `settings` before every call: live_b2.c's seq_live walks it itself
SETTINGS, SET_ENTRIES = APP + 0x8C90, 0x2406A000
mirror_on = [True]


def set_store(items):
    e.uc.mem_write(SET_ENTRIES, b"".join(struct.pack("<HHI", i, 0, v & 0xFFFFFFFF) for i, v in items))
    e.uc.mem_write(SETTINGS, struct.pack("<IIBBHH", 0, SET_ENTRIES, 0, 0, len(items), 96))


def mirror():
    items = [(0x40 + k, k) for k in range(82)]           # ids 0x40..0x91 less these two: neither is 0x79 or 0x1f0
    items[3], items[46] = (0x79, settings.get(0x79, 0)), (0x1F0, settings.get(0x1F0, 0))
    items = [it if it[0] != 0x79 or k == 3 else (0x92, 0) for k, it in enumerate(items)]
    set_store(items)


_call = e.call
e.call = lambda *a, **kw: (mirror() if mirror_on[0] else None, _call(*a, **kw))[1]
e.stub(0x0808C0D8)                            # the list registration (recorded further down)

# what runs: b2_live / bkp_enable entered, and instructions in the cave and bank 2 (stock's stubbed calls not counted)
entered = {"b2_live": 0, "bkp_enable": 0}
for n in entered:
    e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, d, n=n: entered.__setitem__(n, entered[n] + 1),
                  begin=e.sym[n] & ~1, end=e.sym[n] & ~1)
icount = [0]
e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, d: icount.__setitem__(0, icount[0] + 1), begin=0x080F1E78, end=0x081DFFFF)


def select(row, col, layer=0):
    e.uc.mem_write(APP + 0x14, struct.pack("<H", layer << 8 | row << 4 | col))


def midi(kind, ch, note, vel):
    e.uc.mem_write(EV, struct.pack("<B7xIIIHH", kind, ch, note, vel, 0, 0))
    return e.call("live_post", ENGINE, EV)


def jb2(kind, ch, note, vel):
    """JOEBOX 2 (= stock at this call site): the parser's event, posted once, unchanged"""
    return [(kind, ch, note, vel, 0)]


def boot(state=None):
    """A boot: backup SRAM as the last one left it (state), then main's live_register (comp_register calls it while
    the app is built, before the scheduler starts, so before any MIDI is parsed)"""
    if state is not None:
        e.uc.mem_write(STATE, state)
    e.call("live_register", 0x24068000)


def held_words():
    return list(struct.unpack("<4I", bytes(e.uc.mem_read(STATE + 4, 16))))


def held_only(*notes):
    w = [0, 0, 0, 0]
    for n in notes:
        w[n >> 5] |= 1 << (n & 31)
    return w


def stale(tag, note=60, pad=5):
    """the table as a reset with `note` held left it: its bit set, started on `pad`"""
    held = [0, 0, 0, 0]
    held[note >> 5] |= 1 << (note & 31)
    pads = bytearray(64)
    pads[note >> 1] = pad << ((note & 1) * 4)
    return struct.pack("<I4I", tag, *held) + bytes(pads)


ON, OFF, PRESS = 5, 6, 0xC
e.uc.mem_write(STATE, b"\0" * 0x60)
MOTION = 0x38800990                            # munchi.cpp MOTION_ST: the delay type Motion's 44 bytes (the PR's spot)
motion = bytes(range(1, 45))
e.uc.mem_write(MOTION, motion)

# JOEBOX 2's call site is stock's: the parser's one bus post for note on / note off / poly pressure
stock = open(STOCK, "rb").read()
check(stock[0x0804CBF0 - 0x08040000:0x0804CBF4 - 0x08040000] == bl(0x0804CBF0, 0x080518DC),
      "stock's (and JOEBOX 2's) parser posts straight to the bus at 0x0804cbf0")

boot()
# Live Mode Off: everything passes through as stock had it
select(1, 2)
check(midi(ON, 15, 60, 100) == jb2(ON, 15, 60, 100), "off: note on passes through")
check(midi(OFF, 15, 60, 0) == jb2(OFF, 15, 60, 0), "off: note off passes through")

settings[0x1F0] = 1
# On: MIDI Seq channel (Ch 16 = 15) -> pad note on the selected pad (row 1 col 2 -> a = 2 | 1 << 8)
check(midi(ON, 15, 64, 90) == [(0x42, 0x102, 64, 90, 1)], "on: note on goes to the selected pad")
# other channels untouched
check(midi(ON, 9, 36, 127) == jb2(ON, 9, 36, 127), "on: drums channel passes through")
check(midi(PRESS, 15, 64, 50) == jb2(PRESS, 15, 64, 50), "on: poly pressure passes through")
# select another pad while 64 is held: 64's release goes to the pad that started it, new notes to the new pad
select(3, 0)
check(midi(ON, 15, 67, 80) == [(0x42, 0x300, 67, 80, 1)], "on: new selection plays the new pad")
check(midi(OFF, 15, 64, 0) == [(0x43, 0x102, 64, 0, 1)], "on: release reaches the pad the note started on")
# note on with velocity 0 is a release
check(midi(ON, 15, 67, 0) == [(0x43, 0x300, 67, 0, 1)], "on: velocity-0 note on releases")
# a release nobody started (held from before Live Mode) passes through
check(midi(OFF, 15, 50, 0) == jb2(OFF, 15, 50, 0), "on: stray release passes through")
# the same key twice: the old voice is ended first
midi(ON, 15, 70, 100)
check(midi(ON, 15, 70, 110) == [(0x43, 0x300, 70, 0, 1), (0x42, 0x300, 70, 110, 1)], "on: retrigger ends the old note")
midi(OFF, 15, 70, 0)
check(e.r32(STATE) == TAG, "every key up: the table's channel byte is 0 again (the hook's quick look lets notes by)")
# switched Off with a key down: its release reaches the pad AND stock gets the note off JOEBOX 2 would have
midi(ON, 15, 72, 100)
settings[0x1F0] = 0
check(midi(OFF, 15, 72, 0) == [(0x43, 0x300, 72, 0, 1)] + jb2(OFF, 15, 72, 0),
      "Off with a key down: the release ends the pad note and goes to stock as in JOEBOX 2")
check(midi(ON, 15, 72, 100) == jb2(ON, 15, 72, 100) and midi(OFF, 15, 72, 0) == jb2(OFF, 15, 72, 0),
      "... and from then on the same key is stock's, as in JOEBOX 2")
settings[0x1F0] = 1
# selection that is not a pad (a sequence cell, layer 1) or MIDI Seq None: pass through
select(0, 1, layer=1)
check(midi(ON, 15, 60, 100) == jb2(ON, 15, 60, 100), "on: non-pad selection passes through")
check(midi(OFF, 15, 60, 0) == jb2(OFF, 15, 60, 0), "on: ... and its release too")
select(0, 0)
settings[0x79] = 0
check(midi(ON, 15, 60, 100) == jb2(ON, 15, 60, 100), "MIDI Seq None passes through")
check(midi(OFF, 15, 60, 0) == jb2(OFF, 15, 60, 0), "MIDI Seq None: and its release")
settings[0x79] = 16
# every pad corner maps row/col straight through
for r, c in ((0, 0), (0, 3), (3, 3)):
    select(r, c)
    got = midi(ON, 15, 48, 100)
    check(got == [(0x42, c | r << 8, 48, 100, 1)], f"pad r{r}c{c}")
    midi(OFF, 15, 48, 0)

# bank 2 switches backup SRAM on itself before it writes the table (clock and write access off: as never after a boot)
boot()
settings.update({0x1F0: 1, 0x79: 16})
select(0, 0)
e.w32(RCC_AHB4ENR, 0)
e.w32(0x58024800, 0)                                          # PWR_CR1: DBP clear
check(midi(ON, 15, 66, 100) == [(0x42, 0x000, 66, 100, 1)] and e.r32(RCC_AHB4ENR) & (1 << 28) and
      e.r32(0x58024800) & (1 << 8) and e.r32(STATE) == TAG | 16,
      "Live note with backup SRAM off: switched on, then held")
check(midi(OFF, 15, 66, 0) == [(0x43, 0x000, 66, 0, 1)], "... and released")
# the hook's quick look never reads backup SRAM with its clock off (the first cut of the PR faulted so): even with a
# channel byte in the table, a note on another channel then goes to the bus with no read there and no bank 2
bkp_reads = []
e.uc.hook_add(UC_HOOK_MEM_READ, lambda uc, acc, addr, size, val, d: bkp_reads.append(addr) if watch[0] else None,
              begin=0x38800000, end=0x38800FFF)
watch = [False]
e.uc.ctl_flush_tb()                                           # code translated before the hook would not report reads
e.uc.mem_write(STATE, stale(TAG | 16))
e.w32(RCC_AHB4ENR, 0)
for n in entered:
    entered[n] = 0
watch[0] = True
got = midi(ON, 3, 50, 100)
watch[0] = False
check(got == jb2(ON, 3, 50, 100) and not bkp_reads and entered["b2_live"] == 0,
      f"backup SRAM clock off: the hook does not read the table, the note is stock's ({got}, {len(bkp_reads)} reads)")
e.w32(RCC_AHB4ENR, 1 << 28)

# ---- GAP1-3: MIDI Seq changed (to another channel, or to None) with a key down: its release still ends the pad note
for new_seq in (2, 0):
    boot()
    settings.update({0x1F0: 1, 0x79: 1})
    select(0, 0)
    check(midi(ON, 0, 60, 100) == [(0x42, 0x000, 60, 100, 1)], f"GAP1-3 (MIDI Seq -> {new_seq}): Live Mode plays pad 0")
    settings[0x79] = new_seq
    got = midi(OFF, 0, 60, 0)
    check(got == [(0x43, 0x000, 60, 0, 1)] + jb2(OFF, 0, 60, 0),
          f"GAP1-3 (MIDI Seq -> {new_seq}): the Ch 1 release ends pad 0's note, and stock gets it as in JOEBOX 2: "
          f"{got}")
    check(e.r32(STATE) == TAG, f"GAP1-3 (MIDI Seq -> {new_seq}): nothing left held")

# ---- GAP1-2: the auditors' L sequence (res/L_jb2 vs L_jb3): Live Mode On, Ch 1 note on 60, MIDI Seq -> Ch 2, Ch 1
# note off 60, MIDI Seq -> Ch 1 and Live Mode Off, then two notes: from there on every post is JOEBOX 2's
boot()
settings.update({0x1F0: 1, 0x79: 1})
select(0, 0)
midi(ON, 0, 60, 100)
settings[0x79] = 2
check(midi(OFF, 0, 60, 0) == [(0x43, 0x000, 60, 0, 1)] + jb2(OFF, 0, 60, 0),
      "L sequence t14: the Ch 1 release reaches pad 0 and stock")
settings.update({0x79: 1, 0x1F0: 0})
seq = [(ON, 0, 60, 100), (OFF, 0, 60, 0), (ON, 0, 62, 100), (OFF, 0, 62, 0)]
got = [midi(*ev) for ev in seq]
check(got == [jb2(*ev) for ev in seq], f"L sequence t30..t55 (Live Mode Off): JOEBOX 2's posts exactly: {got}")

# ---- MIDI Seq moved with a key down, then Live Mode plays on the new channel: the old pad note is ended first (the
# table follows one channel), and the old key's release later is stock's alone
boot()
settings.update({0x1F0: 1, 0x79: 1})
select(0, 0)
midi(ON, 0, 60, 100)
settings[0x79] = 2
select(1, 1)
check(midi(ON, 1, 64, 100) == [(0x43, 0x000, 60, 0, 1), (0x42, 0x101, 64, 100, 1)],
      "a Live note on the new channel ends the old channel's held note first")
check(held_words() == held_only(64), f"... the table then holds the new channel's note alone: {held_words()}")
check(midi(OFF, 0, 60, 0) == jb2(OFF, 0, 60, 0), "... and the old key's release is stock's, as in JOEBOX 2")
check(midi(ON, 1, 60, 90) == [(0x42, 0x101, 60, 90, 1)],
      "... the old note's number played on the new channel is a plain Live note (no note off for the old pad)")
check(midi(OFF, 1, 60, 0) == [(0x43, 0x101, 60, 0, 1)] and midi(OFF, 1, 64, 0) == [(0x43, 0x101, 64, 0, 1)],
      "... the new key's release is Live Mode's")

# ---- a note held by Live Mode is released on its own channel only: the same note number on another channel (a second
# keyboard, a drum channel) is stock's, as in JOEBOX 2, and leaves the Live note sounding
boot()
settings.update({0x1F0: 1, 0x79: 1})
select(0, 0)
midi(ON, 0, 60, 100)
check(midi(ON, 2, 60, 80) == jb2(ON, 2, 60, 80) and midi(OFF, 2, 60, 0) == jb2(OFF, 2, 60, 0),
      "the same note on another channel while a Live note is held: stock's, as in JOEBOX 2")
check(midi(OFF, 0, 60, 0) == [(0x43, 0x000, 60, 0, 1)] and e.r32(STATE) == TAG,
      "... and the Live note's own release still ends it")

# ---- an event the parser never makes (note > 127, channel > 15) goes to stock untouched and writes nothing past the
# table (its pad nibbles end at 0x38800af3; FX2_OBJ starts at 0x38800b00)
boot()
settings.update({0x1F0: 1, 0x79: 1})
midi(ON, 0, 61, 100)                                           # a held note: the hook hands everything to bank 2
before = bytes(e.uc.mem_read(STATE, 0x100))
check(midi(ON, 0, 200, 100) == jb2(ON, 0, 200, 100) and midi(OFF, 16, 61, 0) == jb2(OFF, 16, 61, 0) and
      bytes(e.uc.mem_read(STATE, 0x100)) == before, "note > 127 / channel > 15: stock's, nothing written")
midi(OFF, 0, 61, 0)

# ---- CODE-5 / IMAGE-6: backup SRAM keeps the table through a reset. Whatever a reset left there (this layout's tag
# with note 60 held on pad 5, or the first layout's "LIV1"), the boot empties it: with Live Mode Off the next note on
# and note off on the MIDI Seq channel are JOEBOX 2's. (The auditors' exp_live.py: before the fix the note off became
# a pad note off, `(0x43, 0x101, 60)`, and stock's never came.)
for name, tag in (("this layout", TAG | 1), ("LIV1 layout", LIV1)):
    e.w32(RCC_AHB4ENR, 0)                                     # a reset: the backup SRAM clock is off again
    boot(stale(tag))
    check(e.r32(RCC_AHB4ENR) & (1 << 28) and e.r32(STATE) == 0, f"{name}: live_register switches backup SRAM on "
          "and zeroes the tag")
    settings.update({0x1F0: 0, 0x79: 1})
    seq = [(ON, 0, 60, 100), (OFF, 0, 60, 0), (ON, 0, 60, 100), (OFF, 0, 60, 0)]
    got = [midi(*ev) for ev in seq]
    check(got == [jb2(*ev) for ev in seq],
          f"{name}: after a reset with note 60 held, Live Mode Off posts JOEBOX 2's: {got}")
    # ... and with Live Mode On the first Live note is its own pad's note on only: no note off for the note the reset
    # left (pad 5 may be playing note 60 from a sequence by then)
    boot(stale(tag))
    settings.update({0x1F0: 1, 0x79: 1})
    select(0, 0)
    got = midi(ON, 0, 64, 100)
    check(got == [(0x42, 0x000, 64, 100, 1)] and held_words() == held_only(64),
          f"{name}: after a reset with note 60 held, the first Live note is its pad's note on alone: {got}")
    check(midi(OFF, 0, 60, 0) == jb2(OFF, 0, 60, 0) and midi(OFF, 0, 64, 0) == [(0x43, 0x000, 64, 0, 1)],
          f"{name}: ... the old note's release is stock's, the new one's Live Mode's")
# a damaged tag (the magic, but a channel byte past 16) is not trusted: the table is emptied before use
e.uc.mem_write(STATE, stale(TAG | 0x31))
settings.update({0x1F0: 1, 0x79: 1})
got = midi(ON, 0, 64, 100)
check(got == [(0x42, 0x000, 64, 100, 1)] and held_words() == held_only(64),
      f"a tag with a channel byte past 16: the table is emptied, the Live note plays alone: {got}")
midi(OFF, 0, 64, 0)
settings.update({0x1F0: 0, 0x79: 1})
# even with the table left valid in the same boot, Live Mode Off never takes stock's event: the held note only adds its
# pad's note off
e.uc.mem_write(STATE, stale(TAG | 1))
got = midi(OFF, 0, 60, 0)
check(got == [(0x43, 0x101, 60, 0, 1)] + jb2(OFF, 0, 60, 0),
      f"Live Mode Off, a held note's release still reaches stock: {got}")

# ---- the quick look (MEMORY-3): with Live Mode Off and nothing held, poly pressure and the notes on other channels go
# to the bus with no bank 2 check and no backup SRAM switch-on: 4 instructions of the hook for poly pressure, 21 and
# stock's own MIDI Seq read for a note (before: b2_live, bkp_enable and bank 2's checks on every one)
boot()
settings.update({0x1F0: 0, 0x79: 1})
for ev, most in (((PRESS, 0, 60, 30), 5), ((PRESS, 3, 60, 30), 5), ((ON, 1, 36, 100), 21), ((OFF, 1, 36, 0), 21),
                 ((ON, 9, 40, 90), 21)):
    for n in entered:
        entered[n] = 0
    icount[0] = 0
    got = midi(*ev)
    check(got == jb2(*ev) and entered == {"b2_live": 0, "bkp_enable": 0} and icount[0] <= most,
          f"quick look {ev}: JOEBOX 2's post, no b2_live / bkp_enable, {icount[0]} instructions (at most {most})")
settings[0x79] = 0
icount[0] = 0
for n in entered:
    entered[n] = 0
check(midi(ON, 0, 60, 100) == jb2(ON, 0, 60, 100) and entered == {"b2_live": 0, "bkp_enable": 0} and icount[0] <= 21,
      "quick look, MIDI Seq None: JOEBOX 2's post, nothing more")
# the same once Live Mode has been used (bank 2 has set the table up, every key is up again: the tag is the magic with
# channel byte 0): the steady state of a unit that plays Live Mode now and then
settings.update({0x1F0: 1, 0x79: 1})
select(0, 0)
midi(ON, 0, 60, 100)
midi(OFF, 0, 60, 0)
settings[0x1F0] = 0
check(e.r32(STATE) == TAG, "after a Live note and its release the tag is the magic, channel byte 0")
for ev, most in (((PRESS, 0, 60, 30), 5), ((ON, 1, 36, 100), 21), ((OFF, 1, 36, 0), 21), ((ON, 9, 40, 90), 21)):
    for n in entered:
        entered[n] = 0
    icount[0] = 0
    got = midi(*ev)
    check(got == jb2(*ev) and entered == {"b2_live": 0, "bkp_enable": 0} and icount[0] <= most,
          f"quick look after Live Mode was used {ev}: JOEBOX 2's post, no b2_live / bkp_enable, {icount[0]} "
          f"instructions (at most {most})")

# ---- Live Mode Off from the boot on: for any mix of notes, velocities, channels and MIDI Seq settings, the posts are
# JOEBOX 2's, one for one
rnd = random.Random(31)
boot()
settings[0x1F0] = 0
bad = []
for i in range(600):
    settings[0x79] = rnd.choice((0, 1, 1, 1, 2, 10, 16))
    ev = (rnd.choice((ON, ON, OFF, PRESS)), rnd.randrange(16), rnd.randrange(128), rnd.choice((0, 1, 64, 127)))
    got = midi(*ev)
    if got != jb2(*ev):
        bad.append((ev, got))
check(not bad, f"Live Mode Off, 600 random events: every post is JOEBOX 2's ({bad[:3]})")

# ---- Live Mode and MIDI Seq switched at random while keys go down and up on a few channels: every event that is not
# Live Mode's own (Live Mode On, MIDI Seq channel, a pad selected) reaches stock as JOEBOX 2 posts it, and once every
# key is up no pad note is left sounding
boot()
select(2, 1)
down, sounding, lost, stray = set(), {}, [], []
for i in range(1500):
    r = rnd.random()
    if r < 0.06:
        settings[0x1F0] ^= 1
    elif r < 0.12:
        settings[0x79] = rnd.choice((0, 1, 2, 3))
    elif r < 0.15:
        select(rnd.randrange(4), rnd.randrange(4))
    ch, note = rnd.randrange(3), rnd.choice((48, 50, 60, 61, 62))
    if (ch, note) in down:
        ev = (OFF, ch, note, 0) if rnd.random() < 0.7 else (ON, ch, note, 0)
        down.discard((ch, note))
    else:
        ev = (ON, ch, note, rnd.choice((1, 90, 127)))
        down.add((ch, note))
    live_ch = settings[0x1F0] == 1 and ch + 1 == settings[0x79]     # Live Mode On, and this is the MIDI Seq channel
    got = midi(*ev)
    stock_posts = [p for p in got if p[0] < 0x40]
    if not live_ch:                                                  # Live Mode Off, or another channel: JOEBOX 2's
        if stock_posts != jb2(*ev):
            lost.append(("stock's event", ev, got))
    elif ev[0] == ON and ev[3]:                                      # Live Mode's note on: taken
        if stock_posts:
            lost.append(("taken event reached stock", ev, got))
    elif stock_posts not in ([], jb2(*ev)):                          # a release there: Live Mode's own, or stock's
        lost.append(("release", ev, got))
    for t, a, n, v, k in got:
        if t == 0x42:
            sounding[(a, n)] = sounding.get((a, n), 0) + 1
        elif t == 0x43 and sounding.get((a, n)):
            sounding[(a, n)] -= 1
        elif t == 0x43:
            stray.append((ev, got))
for ch, note in sorted(down):
    for t, a, n, v, k in midi(OFF, ch, note, 0):
        if t == 0x43 and sounding.get((a, n)):
            sounding[(a, n)] -= 1
        elif t == 0x43:
            stray.append(((OFF, ch, note, 0), "final release"))
check(not lost, f"random switching: stock gets every event that is not Live Mode's ({lost[:3]})")
check(not any(sounding.values()), f"random switching, every key up: no pad note left sounding "
      f"({[k for k, v in sounding.items() if v]})")
check(not stray, f"random switching: every pad note off ends a pad note Live Mode started ({stray[:3]})")
check(e.r32(STATE) == TAG and held_words() == [0, 0, 0, 0], "random switching, every key up: nothing held")

check(bytes(e.uc.mem_read(MOTION, 44)) == motion, "the delay type Motion's state (0x38800990) never touched")
check(0x38800A98 <= STATE and STATE + 84 <= 0x38800B00,
      "the held-note table is at 0x38800aa0, in free backup SRAM: fxout's state ends at 0x38800a97, FX2_OBJ starts at "
      "0x38800b00")

# without bank 2 live: every event goes to the bus as stock posts it, and the table is not touched
settings.update({0x1F0: 1, 0x79: 16})
select(1, 2)
e.uc.mem_write(STATE, stale(TAG | 16))
saved = bytes(e.uc.mem_read(STATE, 0x54))
e.stub(e.sym["b2_live"], value=0)
check(midi(ON, 15, 61, 100) == jb2(ON, 15, 61, 100) and midi(OFF, 15, 60, 0) == jb2(OFF, 15, 60, 0) and
      bytes(e.uc.mem_read(STATE, 0x54)) == saved,
      "bank 2 not live: notes on the MIDI Seq channel pass through as stock, the table untouched")
del e.stubs[e.sym["b2_live"]]

# ---- seq_live (live_b2.c): MIDI Seq and Live Mode in one walk of the store, each its FIRST entry (0 when absent), as two
# of stock's gets: any store layout (both absent, either first, both last, a second entry of either after the first, 0
# .. 96 entries) gives the posts the model of stock's get gives
rnd = random.Random(79)
mirror_on[0] = False
boot()
select(0, 1)
bad = []
for i in range(400):
    n = rnd.choice((0, 1, 2, 3, 5, 47, 82, 96))
    items = [(0x40 + k, rnd.choice((0, 1, 2, 16))) for k in range(n)]
    for pid in (0x79, 0x1F0, 0x79, 0x1F0):
        if n and rnd.random() < 0.7:
            items[rnd.randrange(n)] = (pid, rnd.choice((0, 1, 1, 2, 16)))
    first = {pid: next((v for i_, v in items if i_ == pid), 0) for pid in (0x79, 0x1F0)}
    set_store(items)
    settings.update(first)                               # the hook's quick look reads the same through the stub
    ch = rnd.choice((0, 1, 15))
    live = first[0x1F0] == 1 and first[0x79] == ch + 1
    got = midi(ON, ch, 64, 90) + midi(OFF, ch, 64, 0)
    want = ([(0x42, 0x001, 64, 90, 1), (0x43, 0x001, 64, 0, 1)] if live else jb2(ON, ch, 64, 90) + jb2(OFF, ch, 64, 0))
    if got != want:
        bad.append((items, ch, got, want))
check(not bad, f"seq_live: 400 store layouts, each setting's first entry (0 when absent) decides, as stock's get: {bad[:2]}")
check(e.r32(STATE) == TAG and held_words() == [0, 0, 0, 0], "...and nothing left held")
mirror_on[0] = True

# ...and what a Live Mode note costs, every instruction counted (stock's own get for real, not the stub), the store as a
# booted unit has it: the two gets walked to 0x79 (4th) and again to 0x1f0 (47th); one walk now
settings.update({0x1F0: 1, 0x79: 1})
select(0, 0)
del e.stubs[0x08093E9C]
every_n = [0]
hk = e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s_, d: every_n.__setitem__(0, every_n[0] + 1))
costs = {}
for desc, ev in (("note on", (ON, 0, 60, 100)), ("its note off", (OFF, 0, 60, 0)), ("a note off, nothing held",
                                                                                   (OFF, 0, 61, 0))):
    every_n[0] = 0
    midi(*ev)
    costs[desc] = every_n[0]
e.uc.hook_del(hk)
e.stub(0x08093E9C, get_setting)
check(costs["note on"] <= 460 and costs["its note off"] <= 440 and costs["a note off, nothing held"] <= 120,
      f"a Live Mode key on the MIDI Seq channel, every instruction (the bus post stubbed): {costs} (with two of stock's "
      f"gets, and MIDI Seq read for every note off: 565 / 546 / 152)")
print(f"live: a Live Mode key, every instruction: {costs}")

# image: the parser's bus post now calls live_post; Live Mode is the 7th row of the Tools MIDI page
img = open(OUT, "rb").read()
o = lambda a: a - 0x08040000  # noqa: E731
sym = e.sym
check(img[o(0x0804CBF0):o(0x0804CBF4)] == bl(0x0804CBF0, sym["live_post"]), "call site patched")
check(struct.unpack("<7H", img[o(0x080EEDA8):o(0x080EEDB6)]) == (0x76, 0xE2, 0x79, 0xD3, 0x71, 0x7B, 0x1F0),
      "Tools MIDI page rows")
# the boot's clear: live_register runs from comp_register, which the app's construction calls in place of stock's
# Compressor registration (0x0808d350, in main before the scheduler starts: before any MIDI is parsed)


def bl_target(at):
    h1, h2 = struct.unpack("<HH", img[o(at):o(at) + 4])
    if h1 >> 11 != 0x1E or h2 >> 14 != 3:
        return None
    s = (h1 >> 10) & 1
    off = (s << 24) | ((1 - (((h2 >> 13) & 1) ^ s)) << 23) | ((1 - (((h2 >> 11) & 1) ^ s)) << 22) | \
        ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return at + 4 + (off - (1 << 25) if s else off)


comp = sym["comp_register"] & ~1
check(bl_target(0x0808D350) == comp and
      any(bl_target(a) == sym["live_register"] & ~1 for a in range(comp, comp + 0x200, 2)),
      "live_register runs from comp_register, the patched registration call in main")

# registration: an Off / On list under its own xml name, default Off
regs = []
e.stub(0x0808C0D8, lambda: regs.append((e.arg(1), e.cstr(e.arg(2)), e.r32(e.uc.reg_read(UC_ARM_REG_SP)),
                                        e.cstr(e.r32(e.uc.reg_read(UC_ARM_REG_SP) + 4)))))
e.call("live_register", 0x24068000)
check(regs == [(0x1F0, "Live Mode:", 2, "midilivemode")], f"registration {regs}")
names = []
e.stub(0x0808C0D8, lambda: names.append([e.cstr(e.r32(e.arg(3) + 4 * k)) for k in range(2)]))
e.call("live_register", 0x24068000)
kept_b2 = bytes(e.uc.mem_read(0x08100000, 0xE0000))
e.uc.mem_write(0x08100000, b"\xff" * 0xE0000)   # bank 2 erased while the app is built: the note handling is not there
e.call("live_register", 0x24068000)
e.uc.mem_write(0x08100000, kept_b2)
check(names == [["Off", "On"], ["Off", "---"]], f"its names: Off / On with bank 2; Off / --- without it (JOEBOX 2's "
      f"pattern: the row and a project's value stay) {names}")
adds = []
e.stub(0x08093EF6, lambda: adds.append((e.arg(1), e.arg(2))))
e.call("live_defaults", 0x24068000)
check(adds == [(0x1F0, 0)], f"default {adds}")

check(e.r32(RCC_AHB4ENR) & (1 << 28), "backup SRAM clock switched on before use")
print("live: all checks passed" if not fails else f"live: {fails} FAILED")
sys.exit(1 if fails else 0)
