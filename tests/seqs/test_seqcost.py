"""The sequencer's cost with 16 sequences playing, and that its output is the release's (2.5), under Unicorn.

Real firmware runs for: boot, a project load (16 sample pads, 16 KEYS sequences of 32 notes on 16ths, off-beats and
32nds), the audio, disk and screen tasks; the sequences are set playing on their step grid (as test_stepmod.py finds
them). 160 audio blocks: 32 at each Groove (Swing moved every 8 blocks), then 32 with the Groove and the Swing changed
between every block (4 = out of range: Stock).
Checked: the audio out and every note-on's arguments (FUN_0805cef4: the sequence, its velocity, the sample offset in
the block, the pitch) are byte for byte those of CYBER2.4 + red + peak fixes (the digest below was taken from that
build, this same script); the Groove is read at most once per audio block (it was once per conversion: 32-48); the
audio task's instructions per block, averaged, stay under a ceiling the 2.4 build is over (groove.c's per-block cache
and kept conversion, seqfix.c's slot by cell, cpu.c's b2_live without the call once the verdict is in).
Against the release (2.5, this same script: the same in both FPSCR modes), the mean and the worst block stay at most 2.5's
plus the two costs accepted for 2.6, measured on this scene function by function (2.5 dev against 2.6 dev):
- the ratchet dispatch (ratchet_play.c rt_fast + rt_play_b2 + due_next and seqfix.c seq_play, in place of stepmod.c
  sm_play_b2 + sm): +615.05 a block on average, +1,031 on its costliest block;
- Tools' C/R peaks (monitor.c mon_block and its call in seqsrc_tick): +44.03 on average, +46 at most.
Everything else together must cost no more than 2.5. Here, in 2.6: the delay's gliding read (patches/munchi.py) runs 372
fewer instructions a block, and Monitoring's entry in the global settings store adds 10 to the store's scans.
The whole run twice: with the emulator's FPSCR (0) and, as the unit runs (stock's reset sets FPSCR FZ + DN), with
FZ + DN set from reset on (SEQCOST_FZDN=1, a second process); each digest pinned, both taken from the 2.4 build.
NOT run: the unit's real clock, MIDI clock in, how it sounds.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import collections
import hashlib
import os
import re
import struct
import subprocess

import capstone
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

import fwrig

DIGEST = "87677153a8bcd7a8c55923f1601d3e6d429efecd"   # CYBER2.4 + red + peak fixes, this script (2026-12-22; sequences by number)
DIGEST_FZDN = "87677153a8bcd7a8c55923f1601d3e6d429efecd"   # the same build and script, FPSCR FZ + DN from reset on
FZDN = os.environ.get("SEQCOST_FZDN") == "1"
FZ_DN = 0x03000000
if FZDN:                                                # set before the reset handler runs, so every task inherits it
    _boot = fwrig.Boot.boot

    def _boot_fzdn(self):
        self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | FZ_DN)
        return _boot(self)
    fwrig.Boot.boot = _boot_fzdn
CEILING = 141_000      # audio-task instructions per block, averaged over the 160
V25_MEAN, V25_MAX = 105_506, 390_253          # CYBER2.5 (the release), dev, this script: 105,505.96 / 390,253 a block
RT_MEAN, RT_MAX = 616, 1_031                  # accepted for 2.6: the ratchet dispatch (615.05 / 1,031), see above
MON_MEAN, MON_MAX = 45, 46                    # accepted for 2.6: Tools' C/R peaks (44.03 / 46)
SETTINGS, ENGINE = 0x24020088 + 0x8C90, 0x24037038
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
for q in seqs.values():                            # playing, from the pattern's start
    uc.mem_write(q + 0x58, b"\1"); uc.mem_write(q + 0x30, b"\1"); uc.mem_write(q + 0x60, b"\0")
    uc.mem_write(q + 0xC20, struct.pack("<I", q + 0x320))
uc.mem_write(ENGINE + 0x148, struct.pack("<f", 0.5))
s.setting(SETTINGS, 0x145, 0)
assert s.audio_block()
now = struct.unpack("<q", uc.mem_read(ENGINE, 8))[0]
for k in range(16):                                # the clock's tick at Swing 50: stock's map, straight
    q = seqs[(k // 4, k % 4)]
    o = bytearray(8)
    ok, _ = s.call(0x08069C94, 0x24063F00, ENGINE, now & 0xFFFFFFFF, now >> 32, on="audio")
    t = struct.unpack("<q", uc.mem_read(0x24063F00, 8))[0]
    uc.mem_write(q + 0x320 + 0x38, struct.pack("<q", t + 600 + 37 * k)); uc.mem_write(q + 0x320 + 0x14, b"\0\0\0\0")

LOG, READS, SEQ_ID, FPS = [], [0], {}, set()


def on_note(u, a, sz, d):
    sp = u.reg_read(UC_ARM_REG_SP)
    # the sequence by the order it first played, not its address: the heap it sits on moves when memory before it does
    # (2.5: the reverb's pre-delay takes 464 KB less), and the same object keeps the same number
    seq = SEQ_ID.setdefault(u.reg_read(UC_ARM_REG_R0), len(SEQ_ID))
    FPS.add(u.reg_read(UC_ARM_REG_FPSCR) & FZ_DN)
    LOG.append((seq, u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2), u.reg_read(UC_ARM_REG_R3),
                e.r32(sp) & 0xFFFFFFFF, e.r32(sp + 4) & 0xFFFFFFFF))


uc.hook_add(UC_HOOK_CODE, on_note, begin=0x0805CEF4, end=0x0805CEF4)
uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: READS.__setitem__(0, READS[0] + (s.b.stage == "audio" and u.reg_read(UC_ARM_REG_R1) == 0x145)),
            begin=0x08093E9C, end=0x08093E9C)
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB | capstone.CS_MODE_MCLASS)
ninfo, INS = {}, [0]


def onb(u, a, sz, d):
    if s.b.stage == "audio":
        k = ninfo.get((a, sz))
        if k is None:
            k = ninfo[(a, sz)] = len(list(md.disasm_lite(bytes(u.mem_read(a, sz)), a))) or 1
        INS[0] += k


uc.hook_add(UC_HOOK_BLOCK, onb)
uc.ctl_flush_tb()
h, notes, per, reads_max = hashlib.sha1(), 0, [], 0
swings = [50, 54, 58, 62, 66, 71, 75, 99, 30]


def block():
    global notes, reads_max
    LOG.clear(); READS[0] = 0; INS[0] = 0
    assert s.audio_block(), s.b.crashes
    h.update(s.out()); h.update(repr(LOG).encode())
    notes += len(LOG); per.append(INS[0]); reads_max = max(reads_max, READS[0])
    assert s.disk_step()


for g in range(4):
    s.setting(SETTINGS, 0x145, g)
    for b in range(32):
        if b % 8 == 0:
            uc.mem_write(ENGINE + 0x148, struct.pack("<f", swings[(b // 8 + g) % len(swings)] / 100.0))
        block()
        if b % 4 == 0:
            assert s.gui_frame()
for b in range(32):
    s.setting(SETTINGS, 0x145, (b * 3 + b // 4) % 5)
    uc.mem_write(ENGINE + 0x148, struct.pack("<f", swings[b % len(swings)] / 100.0))
    block()
    if b % 4 == 0:
        assert s.gui_frame()
avg = sum(per) / len(per)
print(f"160 blocks, {notes} note-ons, digest {h.hexdigest()}, audio task {avg:,.0f} instructions a block (max {max(per):,}), "
      f"Groove reads at most {reads_max} a block")
check(f"16 sequences play: {notes} note-ons in 160 blocks", notes >= 30, notes)
mode = "FPSCR FZ + DN (as the unit)" if FZDN else "the emulator's FPSCR (0)"
check(f"{mode}: the audio task ran with it (note-on FPSCR bits {sorted(hex(f) for f in FPS)})",
      FPS == {FZ_DN if FZDN else 0}, FPS)
check(f"{mode}: audio out and every note-on (sequence, velocity, sample offset, pitch) byte for byte the 2.4 build's, "
      "through every Groove and Swing change", h.hexdigest() == (DIGEST_FZDN if FZDN else DIGEST), h.hexdigest())
check(f"the Groove read at most once per audio block (here {reads_max}; 2.4: once per conversion)", reads_max <= 1, reads_max)
check(f"the audio task's instructions per block, averaged: {avg:,.0f}, under {CEILING:,}", avg < CEILING, avg)
cm, cx = V25_MEAN + RT_MEAN + MON_MEAN, V25_MAX + RT_MAX + MON_MAX
check(f"against the release: the mean block {avg:,.0f} instructions, at most 2.5's {V25_MEAN:,} + the ratchet dispatch "
      f"{RT_MEAN:,} + the C/R peaks {MON_MEAN:,} = {cm:,}", avg <= cm, avg)
check(f"against the release: the worst block {max(per):,} instructions, at most 2.5's {V25_MAX:,} + the ratchet dispatch "
      f"{RT_MAX:,} + the C/R peaks {MON_MAX:,} = {cx:,}", max(per) <= cx, max(per))
if not FZDN:                                           # the same run again, as the unit runs
    r = subprocess.run([sys.executable, os.path.abspath(__file__)], env=dict(os.environ, SEQCOST_FZDN="1"),
                       capture_output=True, text=True)
    print("--- FPSCR FZ + DN ---\n" + r.stdout.rstrip() + r.stderr[-2000:])
    fails += r.returncode != 0
print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
