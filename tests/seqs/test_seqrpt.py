"""Note Repeat's first press with the app's Swing and tempo messages in the same audio block: note timing is 2.4's (2.5).

Inside one audio block Note Repeat (repeat_tick, before the engine's tick) converts the clock's sample time to a tick
through groove.c, then the engine handles its messages (FUN_08068cf4: the Swing at clock + 0x148, the tempo base at
clock + 8 .. + 0x1b), then the sequencer converts the same sample time again. 2.5 keeps the block's last conversion;
it must not hand the sequencer the one made before the message. groove.c keys it on those clock words too.
Real firmware runs for: boot, test_seqcost's project (16 sample pads, 16 KEYS sequences playing), the Pads screen with
RPT held; every step presses a pad (repeat_pad_down) and posts the app's own param message (FUN_0804c59c, as
FUN_0809fa50 posts it at 0x0809fd94) for Swing (pid 0xd7), tempo (pid 0x84) or both, then runs the block, all four
Grooves in turn.
Checked: audio out, every note-on (sequence by number, velocity, sample offset, pitch) and every groove_s2t answer
(block, sample time, ticks) are byte for byte the 2.4 build's (digests taken from CYBER2.4, this same script);
the scenario reaches the case (a clock word written between two conversions of the same sample time in one block).
The whole run twice: with the emulator's FPSCR (0), and FZ + DN from reset on, as the unit runs (a second process).
NOT run: the recorder's path (repeat_rec_tick from the recorder; the same key covers it), real MIDI timing.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import re
import struct
import subprocess

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP)

import fwrig
from emu import RET

DIGEST = "172b562abb60f0203511c9198caea7ca202b0f53"   # CYBER2.4 (2026-12-23), this script, the emulator's FPSCR (0)
DIGEST_FZDN = "172b562abb60f0203511c9198caea7ca202b0f53"   # CYBER2.4, this script, FPSCR FZ + DN from reset on
FZDN = os.environ.get("SEQRPT_FZDN") == "1"
FZ_DN = 0x03000000
if FZDN:
    _boot = fwrig.Boot.boot

    def _boot_fzdn(self):
        self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | FZ_DN)
        return _boot(self)
    fwrig.Boot.boot = _boot_fzdn
APP, SETTINGS, CLK = 0x24020088, 0x24020088 + 0x8C90, 0x24037038
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


files = {f"h{k}.wav": fwrig.wav16(12000, seed=10 + k) for k in range(16)}
s = fwrig.Sim(fwrig.IMAGE, True, files)
assert s.ok
e, uc = s.e, s.uc
s.settle(5)
x = s.save_project()[2].decode()
for k in range(16):
    r, c = k // 4, k % 4
    m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ', x)
    x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\h{k}.wav" type="sample">\n{m.group(1)}<params polymode="2" ')
    x = re.sub(rf'(<cell row="{r}" column="{c}" layer="0" filename="[^"]*" type="sample">\n *<params polymode="2" [^\n]*?) polymode="0"', r'\1', x)
NOTE = '<seqevent step="{k}" type="note" strtks="{t}" pitch="{v}" lencount="1" lentks="{n}"/>'
for k in range(16):
    r, c = k // 4, k % 4
    cell = f'<cell row="{r}" column="{c}" layer="1" seqsublayer="0" type="noteseq">'
    m = re.search(re.escape(cell) + r'(\s*<params [^\n]*/>\s*)<sequence/>', x)
    prm = m.group(1).replace('dispmode="0"', 'dispmode="1"').replace('seqpadmapdest="0"', f'seqpadmapdest="{k}"').replace('seqplayenable="0"', 'seqplayenable="1"')
    ev = [(j * 240 + (0 if j % 3 else 60 * (k % 2)), 48 + (j * 5 + k) % 24, 240 + 120 * (j % 4)) for j in range(32)]
    x = x.replace(m.group(0), cell + prm + "<sequence>" + "".join(NOTE.format(k=j, t=t, v=v, n=n) for j, (t, v, n) in enumerate(ev)) + "</sequence>")
assert s.request_load(x.encode())[0]
for _ in range(80):
    assert s.step(gui=True), s.b.crashes
mem = bytes(uc.mem_read(0xC0000000, 0x2000000))
seqs, i, w = {}, 0, struct.pack("<I", 0x080D0744)
while (i := mem.find(w, i)) >= 0:
    if i % 4 == 0:
        sid = struct.unpack_from("<I", mem, i + 0x18)[0]
        if sid & ~0x303 == 0x10000:
            seqs[(sid >> 8 & 3, sid & 3)] = 0xC0000000 + i
    i += 4
assert len(seqs) == 16, len(seqs)
for q in seqs.values():
    uc.mem_write(q + 0x58, b"\1"); uc.mem_write(q + 0x30, b"\1"); uc.mem_write(q + 0x60, b"\0")
    uc.mem_write(q + 0xC20, struct.pack("<I", q + 0x320))
uc.mem_write(CLK + 0x148, struct.pack("<f", 0.5))
assert s.audio_block()
now = struct.unpack("<q", uc.mem_read(CLK, 8))[0]
for k in range(16):
    q = seqs[(k // 4, k % 4)]
    s.call(0x08069C94, 0x24063F00, CLK, now & 0xFFFFFFFF, now >> 32, on="audio")
    t = struct.unpack("<q", uc.mem_read(0x24063F00, 8))[0]
    uc.mem_write(q + 0x320 + 0x38, struct.pack("<q", t + 300 + 37 * k)); uc.mem_write(q + 0x320 + 0x14, b"\0\0\0\0")


def tcall(fn, *args, count=80_000_000):           # a call on the screen task, as the app makes it
    saved = uc.context_save()
    uc.context_restore(s.tasks["gui"]["ctx"])
    for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(reg, v & 0xFFFFFFFF)
    sp = (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7
    for n, v in enumerate(args[4:]):
        uc.mem_write(sp + 4 * n, struct.pack("<I", v & 0xFFFFFFFF))
    uc.reg_write(UC_ARM_REG_SP, sp); uc.reg_write(UC_ARM_REG_LR, RET | 1)
    s.running, s.yielded, s.skip_yield = "gui", False, False
    s.b.stage = "tcall"
    uc.emu_start(fn | 1, RET, count=count)
    s.running = None
    assert not s.yielded and uc.reg_read(UC_ARM_REG_PC) == RET, "yielded"
    uc.context_restore(saved)


NOTES, CONV, PEND, HOOKED, SEQ_ID, FPS = [], [], [], set(), {}, set()
BN = [0]
SEEN = {}            # this block's conversions: sample time -> clock words written since (the case 2.5 must get right)
CASE = [0]
WATCH = set(range(CLK + 8, CLK + 0x1C)) | set(range(CLK + 0x148, CLK + 0x14C))


def on_note(u, a, sz, d):
    sp = u.reg_read(UC_ARM_REG_SP)
    seq = SEQ_ID.setdefault(u.reg_read(UC_ARM_REG_R0), len(SEQ_ID))
    FPS.add(u.reg_read(UC_ARM_REG_FPSCR) & FZ_DN)
    NOTES.append((BN[0], seq, u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2), u.reg_read(UC_ARM_REG_R3),
                  e.r32(sp) & 0xFFFFFFFF, e.r32(sp + 4) & 0xFFFFFFFF))


def on_ret(u, a, sz, d):
    while PEND and PEND[-1][0] == a and u.reg_read(UC_ARM_REG_SP) >= PEND[-1][1]:
        _, _, rec, outp = PEND.pop()
        rec.append(struct.unpack("<q", u.mem_read(outp, 8))[0])


def on_conv(u, a, sz, d):
    if s.b.stage != "audio":
        return
    lr = u.reg_read(UC_ARM_REG_LR) & ~1
    t = u.reg_read(UC_ARM_REG_R2) | u.reg_read(UC_ARM_REG_R3) << 32
    if SEEN.get(t):
        CASE[0] += 1
    SEEN[t] = False
    rec = [BN[0], t]
    CONV.append(rec)
    PEND.append((lr, u.reg_read(UC_ARM_REG_SP), rec, u.reg_read(UC_ARM_REG_R0)))
    if lr not in HOOKED:
        HOOKED.add(lr)
        u.hook_add(UC_HOOK_CODE, on_ret, begin=lr, end=lr)


def on_write(u, acc, a, sz, v, d):
    if s.b.stage == "audio" and any(b in WATCH for b in range(a, a + sz)):
        for t in SEEN:
            SEEN[t] = True


uc.hook_add(UC_HOOK_CODE, on_note, begin=0x0805CEF4, end=0x0805CEF4)
g = e.sym["groove_s2t"] & ~1
uc.hook_add(UC_HOOK_CODE, on_conv, begin=g, end=g)
uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=CLK, end=CLK + 0x150)
uc.ctl_flush_tb()
h = hashlib.sha1()


def block():
    SEEN.clear()
    assert s.audio_block(), s.b.crashes
    h.update(s.out())
    BN[0] += 1
    assert s.disk_step(), s.b.crashes


s.call(0x0809EAEC, APP, 2, 0, 0)                 # the Pads screen
uc.mem_write(CLK + 0x38, b"\1")                  # playing
s.call(e.sym["repeat_hold"], 1)                  # RPT held
for _ in range(3):
    block()
pads = [(0, 0), (1, 2), (3, 1), (2, 2), (0, 3), (2, 0)]
swing = [62, 50, 71, 54, 66, 58]
bpm = [97, 120, 143, 88, 131, 105]
for n in range(36):
    p = pads[n % len(pads)]
    s.setting(SETTINGS, 0x145, n % 4)
    s.call(e.sym["repeat_pad_down"], APP, p[0] << 8 | p[1], 60, 100)
    mode = (n // 12) % 3                          # 12 steps Swing, 12 tempo, 12 both
    if mode in (0, 2):
        tcall(0x0804C59C, 0x2400A9C0, 0x10400, 0xD7, swing[n % 6], 0, 0)
    if mode in (1, 2):
        tcall(0x0804C59C, 0x2400A9C0, 0x10400, 0x84, bpm[n % 6], 0, 0)
    block()
    s.call(e.sym["repeat_pad_up"], APP, p[0] << 8 | p[1], 60, 0)
    for _ in range(3):
        block()
    assert s.gui_frame()
open_ = [c for c in CONV if len(c) < 3]
h.update(repr(NOTES).encode())
h.update(repr(CONV).encode())
d = h.hexdigest()
print(f"{BN[0]} blocks, {len(NOTES)} note-ons, {len(CONV)} conversions, {CASE[0]} after a clock write in the same block, "
      f"digest {d}")
mode = "FPSCR FZ + DN (as the unit)" if FZDN else "the emulator's FPSCR (0)"
check(f"{mode}: the audio task ran with it (note-on FPSCR bits {sorted(hex(f) for f in FPS)})",
      FPS == {FZ_DN if FZDN else 0}, FPS)
check(f"sequences play and Note Repeat converts: {len(NOTES)} note-ons, {len(CONV)} conversions, every one answered",
      len(NOTES) >= 20 and len(CONV) > 1000 and not open_, (len(NOTES), len(CONV), len(open_)))
check(f"the case is reached: {CASE[0]} conversions of a sample time already converted in the block, after the Swing "
      "or the tempo changed in between", CASE[0] >= 20, CASE[0])
check(f"{mode}: audio out, every note-on and every conversion byte for byte the 2.4 build's",
      d == (DIGEST_FZDN if FZDN else DIGEST), d)
if not FZDN:
    r = subprocess.run([sys.executable, os.path.abspath(__file__)], env=dict(os.environ, SEQRPT_FZDN="1"),
                       capture_output=True, text=True)
    print("--- FPSCR FZ + DN ---\n" + r.stdout.rstrip() + r.stderr[-2000:])
    fails += r.returncode != 0
print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
