"""Ratchets: saving, loading and playback (ratchet.h, savexml.c, patches/seqfix.py, ratchet_play.c), under
Unicorn on this build's image.

Real firmware runs for: boot, project loads through the real loader, the audio / disk / GUI tasks, the sequencer tick
FUN_0805d8c4 and its player FUN_0805d1d8 (bank 1 seq_play -> bank 2 rt_play_b2), with sequences set playing on their
step grid as test_seqcost.py does.

The reference for every hit is the same project with the hits written as real notes, in tick mode (Step Mode off): a
ratchet of n hits on a note of L ticks is n notes at round(k x L / n), each L / n long, same key, velocity and channel.
Checked, block by block: the audio out, every note-on (FUN_0805cef4: sequence, key, velocity, sample offset, channel)
and note-off (FUN_0805d070), and every message posted to the engine's queues, except the app's queue status messages
(voice positions: they report the pattern, which differs) - for PADS, KEYS and MIDI, Step Mode on and off, gate 100 % /
50 % / 37 %, Swing and Groove moving, A:B 1:2 (the whole ratchet on its loop, nothing on the other), 1/64 (8 plays as
4), the worst case (16 sequences x8 at 1/32, 300 BPM: no note message dropped anywhere; MIDI: the hits wait instead of
pushing other notes out of the queue, where the written-out notes overflow it).
Also: chance (PLAY 50 %): rand() is called exactly as often as without the ratchets, and the ratchet plays whole or not
at all, on the same steps as the plain notes; stop / restart / a jump drop the pending hits; without BBEXTRA a ratchet
plays as the one plain note it was; save -> load keeps the count, a project without ratchets saves the base's bytes;
seq_play's register contract with rt_play_b2 (cave.elf); bank 2's Step Len table against FUN_0805cac0; the cost.
Also: the table full of dead entries (a sequence stopped, another switched to MOD mid-ratchet) does not stop another
sequence's ratchets; PLAY 50 % with rolls exactly on the boundary (% 100 == 50 plays); PLAY 1:2 from a loop start that
is not a multiple of the loop length; tick-mode spans that n does not divide (hit k at round(k x L / n)); the table full
while the sequence holding its live entries is called after the one needing an entry (they stay, that note plays plain);
a plain note listed before a ratchet on the same step (PADS / KEYS / MIDI); Step Len modulated (FUN_0806fbd8's sum);
PLAY 8:8 (the last A:B condition: once in 8 loops) and 2:2; an ALWAYS note listed before an A:B ratchet on the same
step (PADS / KEYS / MIDI: silent on its off loops although a note-on is already queued in that block); Step Mode off,
an ALWAYS note one block before a 1:2 ratchet (silent on its off loops although the app queue's first slot still holds
the block before's note-on); the broadcast queue held full as the app queue is (hits wait, then drop); two pending
ratchets of one sequence tied at one tick while their table entries run against their start order (the first started
plays first); Step Mode lengths that are not a multiple of 960 (floored to whole steps, as the player does);
PLAY 1 % and 99 % (the ends of the chance range); the table full while the needing call is the tail of a split block
(a > 0: the live entries of a sequence called after it stay); the broadcast queue at exactly 48 as the merge reads it;
a new ratchet's later hits due in hit 1's own block (Step Mode off, notes of 6..40 ticks).
NOT run: the unit's real clock and transport (stop / restart are the tick's own flags here), MIDI out on the wire, how
it sounds.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import collections
import hashlib
import re
import struct
import subprocess

import capstone
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_S0, UC_ARM_REG_SP)

import fwrig

SETTINGS, CLOCK = 0x24020088 + 0x8C90, 0x24037038
NOTE_ON, NOTE_OFF, POST, PLAYER, STEPLEN, RAND = 0x0805CEF4, 0x0805D070, 0x0804F504, 0x0805D1D8, 0x0805CAC0, 0x080C89D4
RAND_STATE = 0x240000DC
Q_APP = 0x15238
E_QUEUES = 0x24049918   # the player's fifth argument: the engine's queues (checked against every note-on's)
NOTE_MSGS = {0x11, 0x12, 0x47, 0x48, 0x50, 0x51, 0x54, 0x55}
BASE_SAVE = "3433d05048884748"     # sha256[:16] of the no-ratchet project as the base build (CYBER2.5 + EUCLID fix) saves it
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


def j3_defines():
    d = {}
    for line in open("src/core/j3.h"):
        m = re.match(r"#define (J3_\w+) (.+?)(/\*|$)", line)
        if m:
            d[m.group(1)] = m.group(2).strip()
    v = {}

    def ev(name):
        if name not in v:
            x = re.sub(r"(0x[0-9a-fA-F]+|\d+)u\b", r"\1", d[name])
            x = re.sub(r"\bJ3_\w+\b", lambda m: str(ev(m.group(0))), x)
            v[name] = eval(x)
        return v[name]
    return {k: ev(k) for k in d if not k.endswith("PTR_OFFSET")}


J3 = j3_defines()


class Rig:
    """One booted image; projects loaded into it one after another (the ratchet state cleared between)."""

    def __init__(self, b2live=True):
        files = {f"h{k}.wav": fwrig.wav16(12000, seed=10 + k) for k in range(16)}
        self.s = s = fwrig.Sim(fwrig.IMAGE, b2live, files)
        assert s.ok
        self.e, self.uc = s.e, s.uc
        s.settle(5)
        self.template = s.save_project()[2].decode()
        self.log, self.posts, self.drops, self.ids = [], [], collections.Counter(), {}
        self.rand_calls = collections.Counter()
        self.e0, self.started, self.e_seen = E_QUEUES, [], set()
        uc, e = self.uc, self.e

        def num(q):
            return self.ids.setdefault(q, len(self.ids))

        def on_on(u, a, sz, d):
            sp = u.reg_read(UC_ARM_REG_SP)
            self.e_seen.add(e.r32(sp + 4) & 0xFFFFFFFF)
            self.log.append(("on", num(u.reg_read(UC_ARM_REG_R0)), u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2),
                             u.reg_read(UC_ARM_REG_R3), e.r32(sp) & 0xFFFF))

        def on_off(u, a, sz, d):
            self.log.append(("off", num(u.reg_read(UC_ARM_REG_R0)), u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2),
                             u.reg_read(UC_ARM_REG_R3) & 0xFFFF))

        def on_post(u, a, sz, d):
            if s.b.stage != "audio":
                return
            q = u.reg_read(UC_ARM_REG_R0)
            full = (e.r32(q + 0x600) & 0xFFFFFFFF) > 0x3F
            m = bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1), 24))
            self.posts.append((q, m))
            if full:
                self.drops[(q, m[0])] += 1

        def on_rand(u, a, sz, d):
            if s.b.stage == "audio":
                self.rand_calls[u.reg_read(UC_ARM_REG_LR) & ~1] += 1
        uc.hook_add(UC_HOOK_CODE, on_on, begin=NOTE_ON, end=NOTE_ON)
        uc.hook_add(UC_HOOK_CODE, on_off, begin=NOTE_OFF, end=NOTE_OFF)
        uc.hook_add(UC_HOOK_CODE, on_post, begin=POST, end=POST)
        uc.hook_add(UC_HOOK_CODE, on_rand, begin=RAND, end=RAND)
        # The rig sets sequences playing behind the app's back (as test_seqcost.py); some 620 blocks after boot the
        # engine then broadcasts its own stop (message 0x32, FUN_0805f410 from 0x08050ad6) and the sequences cannot be
        # set playing again. Here the transport keeps running: that broadcast is not sent (counted).
        self.stops_held = 0

        def bcast():
            if e.r8(e.arg(1)) == 0x32:
                self.stops_held += 1
                e.ret()
        e.stubs[0x0805F410] = bcast
        uc.ctl_flush_tb()                        # code already translated gets the hooks too

    def build(self, seqs, tempo=None):
        """seqs: {k: dict(mode 0 PADS / 1 KEYS / 2 MIDI, step 1 / 0, steplen, gate (dutycyc), count, events=[(start,
        len, pitch, velocity, cond, value2, chan)])}"""
        x = self.template
        for k in range(16):
            r, c = k // 4, k % 4
            m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ', x)
            x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\h{k}.wav" type="sample">\n{m.group(1)}<params polymode="2" ')
            x = re.sub(rf'(<cell row="{r}" column="{c}" layer="0" filename="[^"]*" type="sample">\n *<params polymode="2" [^\n]*?) polymode="0"', r'\1', x)
        for k, q in seqs.items():
            r, c = k // 4, k % 4
            cell = f'<cell row="{r}" column="{c}" layer="1" seqsublayer="0" type="noteseq">'
            m = re.search(re.escape(cell) + r'(\s*<params [^\n]*/>\s*)<sequence/>', x)
            prm = m.group(1).replace('dispmode="0"', f'dispmode="{q.get("mode", 1)}"').replace('seqpadmapdest="0"', f'seqpadmapdest="{k}"')
            prm = prm.replace('seqplayenable="0"', 'seqplayenable="1"').replace('seqstepmode="1"', f'seqstepmode="{q.get("step", 1)}"')
            for attr, key, dflt in (("notesteplen", "steplen", "10"), ("dutycyc", "gate", "1000"), ("notestepcount", "count", "16")):
                if q.get(key) is not None:
                    prm = prm.replace(f'{attr}="{dflt}"', f'{attr}="{q[key]}"')
            ev = []
            unit = 960 if q.get("step", 1) else 240
            for (t, n, p, v, cond, v2, ch) in q["events"]:
                a = f'<seqevent step="{t // unit}"' + (f' chan="{ch}"' if ch else "")
                a += f' type="note" strtks="{t}" pitch="{p}" lencount="{max(1, n // unit)}" lentks="{n}"'
                a += (f' velocity="{v}"' if v else "") + (f' cond="{cond}"' if cond else "") + (f' value2="{v2}"' if v2 else "")
                ev.append(a + "/>")
            x = x.replace(m.group(0), cell + prm + "<sequence>" + "".join(ev) + "</sequence>")
        if tempo:
            x = re.sub(r'globtempo="[^"]*"', f'globtempo="{tempo}"', x, count=1)
        return x

    def load(self, xml):
        s = self.s
        assert s.request_load(xml.encode())[0]
        for _ in range(80):
            assert s.step(gui=True), s.b.crashes
        mem = bytes(self.uc.mem_read(0xC0000000, 0x2000000))
        self.seqs, i, w = {}, 0, struct.pack("<I", 0x080D0744)
        while (i := mem.find(w, i)) >= 0:
            if i % 4 == 0:
                sid = struct.unpack_from("<I", mem, i + 0x18)[0]
                if sid & ~0x303 == 0x10000:
                    self.seqs[(sid >> 8 & 3) * 4 + (sid & 3)] = 0xC0000000 + i
            i += 4
        self.ids.clear()
        self.clear_rt()

    def j3(self):
        return self.s.call(self.e.sym["j3_block"])[1] & 0xFFFFFFFF

    def clear_rt(self):
        if "rt_play" in self.e.sym and self.j3():
            self.uc.mem_write(self.j3() + J3["J3_RTPLAY"], bytes(J3["J3_RTPLAY_BYTES"]))

    def rt_used(self):
        return self.e.r32(self.j3() + J3["J3_RTPLAY"]) & 0xFFFFFFFF

    def tick_now(self):
        uc = self.uc
        now = struct.unpack("<q", uc.mem_read(CLOCK, 8))[0]
        self.s.call(0x08069C94, 0x24063F00, CLOCK, now & 0xFFFFFFFF, now >> 32, on="audio")
        return struct.unpack("<q", uc.mem_read(0x24063F00, 8))[0]

    def start(self, ks, off=600):
        s, uc = self.s, self.uc
        for q in self.seqs.values():
            uc.mem_write(q + 0x58, b"\0")
        for k in ks:
            q = self.seqs[k]
            uc.mem_write(q + 0x58, b"\1"); uc.mem_write(q + 0x30, b"\1"); uc.mem_write(q + 0x60, b"\0"); uc.mem_write(q + 0x51, b"\1")
            uc.mem_write(q + 0xC20, struct.pack("<I", q + 0x320))
        self.started = list(ks)
        uc.mem_write(CLOCK + 0x148, struct.pack("<f", 0.5))
        s.setting(SETTINGS, 0x145, 0)
        assert s.audio_block()
        # the clock's tick anchor (clock + 8: ticks, + 0x10: the sample they were at; FUN_0804d708) set to 0 ticks now:
        # each run's load changed the tempo on a different sample, and Swing works on the clock's own grid
        uc.mem_write(CLOCK + 8, struct.pack("<qq", 0, struct.unpack("<q", uc.mem_read(CLOCK, 8))[0]))
        t = self.tick_now()
        for k in ks:
            self.rebase(k, t + off)

    def rebase(self, k, base):
        q = self.seqs[k]
        self.uc.mem_write(q + 0x320 + 0x38, struct.pack("<q", base)); self.uc.mem_write(q + 0x320 + 0x14, b"\0\0\0\0")

    def run(self, nb, each=None, gui_every=4):
        """-> per block: (audio out, note log, posts) with the app queue's status messages left out"""
        s, per = self.s, []
        for b in range(nb):
            if each:
                each(b)
            self.log.clear(); self.posts.clear()
            assert s.audio_block(), s.b.crashes
            e0 = self.e0
            posts = [(q - e0, m) for q, m in self.posts if q - e0 != Q_APP or m[0] in NOTE_MSGS]
            per.append((s.out(), list(self.log), posts))
            assert s.disk_step()
            if gui_every and b % gui_every == 0:
                assert s.gui_frame()
        if self.e_seen - {E_QUEUES}:
            check(f"rig: the engine's queues are at {E_QUEUES:#x} (note-ons said {sorted(map(hex, self.e_seen))})", False)
        # a run cut short would compare silence
        stopped = [k for k in self.started if not self.uc.mem_read(self.seqs[k] + 0x30, 1)[0]]
        if stopped and self.uc.mem_read(self.seqs[stopped[0]] + 0x58, 1)[0]:
            check(f"rig: the sequences played the whole run (stopped: {stopped})", False)
        return per

    def drops_rel(self):
        e0 = self.e0
        return {(q - e0, t): v for (q, t), v in self.drops.items()}


def ons(per, seq=None):
    return [(b, x) for b, (_, log, _) in enumerate(per) for x in log if x[0] == "on" and (seq is None or x[1] == seq)]


def same(a, b):
    """blocks where a and b differ"""
    return [i for i in range(min(len(a), len(b))) if a[i] != b[i]] + ([len(a)] if len(a) != len(b) else [])


def written_out(events, step_ticks, hits_of=lambda v2: v2 if v2 in (2, 4, 8) else 1):
    """a Step Mode event list -> the tick-mode notes its ratchets stand for (every hit a real note)"""
    out = []
    for (t, n, p, v, cond, v2, ch) in events:
        t0, span, h = t // 960 * step_ticks, n // 960 * step_ticks, hits_of(v2)
        for k in range(h):
            out.append((t0 + (k * span + h // 2) // h, span // h, p, v, cond, 0, ch))
    return sorted(out, key=lambda x: x[0])


def play(spec, nb, tempo=300, off=600, each=None, b2live=True, prof=None):
    """A fresh boot for every run: the rig sets the sequences playing behind the app's back, and some 620 blocks after
    boot the engine stops them by itself (as a stop from the transport would), so one load and one run per boot."""
    r = Rig(b2live)
    r.load(r.build(spec, tempo))
    r.start(list(spec), off); r.drops.clear()
    if prof:
        prof(r)
    per = r.run(nb, (lambda b: each(r, b)) if each else None)
    return r, per


def compare(label, a_spec, b_spec, nb, tempo=300, off=600, each=None):
    ra, A = play(a_spec, nb, tempo, off, each)
    rb, B = play(b_spec, nb, tempo, off, each)
    d = same(A, B)
    na, nbn = len(ons(A)), len(ons(B))
    check(f"{label}: audio, note-ons / -offs and queued note messages block for block those of the hits written out "
          f"({na} note-ons in {nb} blocks)", not d and na == nbn and na > 0, (d[:5], na, nbn))
    return A, B, ra, rb


ELF = "out/cave.elf"
syms = {}
for line in subprocess.run(["arm-none-eabi-nm", ELF], capture_output=True, text=True, check=True).stdout.splitlines():
    p = line.split()
    if len(p) == 3:
        syms[p[2]] = int(p[0], 16)

# ---- 1. seq_play's register contract with rt_play_b2 (bank 1 hands bank 2 its registers, not arguments)
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB | capstone.CS_MODE_MCLASS)
md.detail = True
img = open(fwrig.IMAGE, "rb").read()


def code_at(addr, n):
    return img[addr - 0x08040000:addr - 0x08040000 + n] if addr < 0x08100000 else open("out/bank2.bin", "rb").read()[addr - 0x08100000:addr - 0x08100000 + n]


ok_contract, why = "rt_play_b2" in syms and "seq_play" in syms, []
if ok_contract:
    sp_, src, call = 0, {}, None
    for ins in md.disasm(code_at(syms["seq_play"] & ~1, 0x90), syms["seq_play"] & ~1):
        if ins.mnemonic in ("bl", "blx") and ins.op_str.lstrip("#").startswith("0x") and int(ins.op_str.lstrip("#"), 16) == syms["rt_play_b2"] & ~1:
            call = ins.address
            break
        regs_w = [ins.reg_name(r) for r in ins.regs_access()[1]]
        if ins.mnemonic in ("push", "push.w", "stmdb"):
            sp_ += 4 * len(ins.operands)
            continue
        if ins.mnemonic.startswith("sub") and ins.op_str.startswith("sp, #"):
            sp_ += int(ins.op_str.split("#")[1], 0)
            continue
        if ins.mnemonic in ("mov", "movs") and len(ins.operands) == 2 and ins.operands[1].type == capstone.arm.ARM_OP_REG:
            src[ins.reg_name(ins.operands[0].reg)] = ins.reg_name(ins.operands[1].reg)
        elif ins.mnemonic.startswith("add") and ins.op_str.startswith("r1, sp, #"):
            src["r1"] = ("sp", int(ins.op_str.split("#")[1], 0))
        else:
            for r in regs_w:
                if r in ("r4", "r5", "r6", "r7", "r1"):
                    src[r] = "?" + ins.mnemonic
    want = {"r4": "r0", "r5": "r2", "r6": "r3", "r7": "r1"}
    ok_contract = call is not None and all(src.get(k) == v for k, v in want.items()) and isinstance(src.get("r1"), tuple)
    e_ofs = sp_ - src["r1"][1] if ok_contract else None
    ldr = next(iter(md.disasm(code_at((syms["rt_play_b2"] & ~1) + 4, 2), (syms["rt_play_b2"] & ~1) + 4)), None)
    ok_contract = ok_contract and ldr is not None and ldr.op_str == f"r3, [r1, #{e_ofs:#x}]"
    why = (src, sp_, e_ofs, ldr and ldr.op_str)
check("seq_play calls rt_play_b2 with r4 = seq, r5 = a, r6 = b, r7 = clock, r1 = &now, and rt_play_b2 reads e at r1 + "
      "seq_play's own frame offset (cave.elf)", ok_contract, why)

# ---- 2. playback, bank 2 live
rig = Rig(True)
e = rig.e
have = "rt_play" in e.sym

# the Step Len table bank 2 keeps against FUN_0805cac0, every entry (no modulation on Step Len)
rig.load(rig.build({0: dict(mode=1, events=[(0, 960, 60, 0, 0, 0, 0)])}))
q = rig.seqs[0]
bad = []
for idx in range(15):
    rig.uc.mem_write(q + 0x320, struct.pack("<I", idx))
    rig.uc.mem_write(q + 0xC20, struct.pack("<I", q + 0x320))
    rig.s.call(STEPLEN, 0x24063F00, q, on="audio")
    got = struct.unpack("<q", rig.uc.mem_read(0x24063F00, 8))[0]
    mine = struct.unpack_from("<H", open("out/bank2.bin", "rb").read(), syms["steps960"] - 0x08100000 + 2 * idx)[0] if "steps960" in syms else -1
    if got != mine:
        bad.append((idx, got, mine))
rig.uc.mem_write(q + 0x320, struct.pack("<I", 10))
check("bank 2's Step Len ticks are FUN_0805cac0's for all 15 Step Lens (1/64 = index 14 = 60 ticks)", not bad, bad)

# One project, nine sequences, against the same with every hit written out as a tick-mode note:
#   0 KEYS, 1 PADS, 2 MIDI: x4, x2 over 2 steps, x8, plain, a chord of x4 + x2 (hits at the same tick), x8 over 3 steps
#   3 KEYS at gate 50 %; 4 KEYS, Step Mode off, gate 37 % (not exact in float), notes of 240 / 160 / 96 / 400 ticks
#   6 1/64 (x8 plays x4); 7 1/32T (x8 is 8); 8 MIDI over 3 steps at gate 50 %
T16 = 240
EV1 = [(0, 960, 60, 0, 0, 4, 0), (2 * 960, 2 * 960, 62, 90, 0, 2, 0), (5 * 960, 960, 64, 0, 0, 8, 0), (7 * 960, 960, 60, 0, 0, 0, 0),
       (8 * 960, 960, 65, 0, 0, 4, 0), (8 * 960, 960, 67, 0, 0, 2, 0), (9 * 960, 3 * 960, 69, 70, 0, 8, 0)]
PADS1 = [(t, n, 0, v, c, v2, 0x100 | (p % 16)) for (t, n, p, v, c, v2, ch) in EV1]
EVT = [(0, 240, 60, 0, 0, 4, 0), (480, 160, 62, 0, 0, 8, 0), (800, 96, 64, 0, 0, 2, 0), (1200, 400, 65, 0, 0, 8, 0)]
WT = sorted([(t + (k * n + v2 // 2) // v2, n // v2, p, v, c, 0, ch) for (t, n, p, v, c, v2, ch) in EVT for k in range(v2)], key=lambda x: x[0])
EAB = [(0, 960, 60, 0, 100, 4, 0), (960, 960, 62, 0, 0, 2, 0)]
E64 = [(0, 960, 60, 0, 0, 8, 0), (2 * 960, 960, 62, 0, 0, 4, 0), (4 * 960, 960, 64, 0, 0, 2, 0)]
EM = [(0, 3 * 960, 70, 0, 0, 8, 0), (4 * 960, 960, 72, 0, 0, 4, 0)]
A1 = {0: dict(mode=1, count=12, events=EV1), 1: dict(mode=0, count=12, events=PADS1), 2: dict(mode=2, count=12, events=EV1),
      3: dict(mode=1, count=12, gate=500, events=EV1), 4: dict(mode=1, step=0, gate=370, count=8, events=EVT),
      6: dict(mode=1, steplen=14, count=8, events=E64),
      7: dict(mode=1, steplen=13, count=8, events=E64), 8: dict(mode=2, count=8, gate=500, events=EM)}
B1 = {0: dict(mode=1, step=0, count=12, events=written_out(EV1, T16)), 1: dict(mode=0, step=0, count=12, events=written_out(PADS1, T16)),
      2: dict(mode=2, step=0, count=12, events=written_out(EV1, T16)), 3: dict(mode=1, step=0, count=12, gate=500, events=written_out(EV1, T16)),
      4: dict(mode=1, step=0, gate=370, count=8, events=WT),
      6: dict(mode=1, step=0, steplen=14, count=8, events=written_out(E64, 60, lambda v2: min(v2, 4))),
      7: dict(mode=1, step=0, steplen=13, count=8, events=written_out(E64, 80)),
      8: dict(mode=2, step=0, count=8, gate=500, events=written_out(EM, T16))}
A, B, ra, rb = compare("KEYS / PADS / MIDI, Step Mode on and off, gates 100 / 50 / 37 %, 1/64, 1/32T", A1, B1, 280)
seqno = {ra.seqs[k]: k for k in A1}
byseq = collections.defaultdict(list)
for b, x in ons(A):
    byseq[seqno[[q for q, n in ra.ids.items() if n == x[1]][0]]].append((b, x[2]))
check("...KEYS: x4 / x2 / x8 / plain / a chord of x4 + x2 / x8 over 3 steps give 4 + 2 + 8 + 1 + 6 + 8 note-ons on their keys",
      [k for _, k in byseq[0]] == [60] * 4 + [62] * 2 + [64] * 8 + [60] + [65, 67, 65, 65, 67, 65] + [69] * 8, byseq[0])
check("...1/64: x8 plays x4, x4 x4, x2 x2 (10); 1/32T: x8 x8 (14)", len(byseq[6]) == 10 and len(byseq[7]) == 14, (len(byseq[6]), len(byseq[7])))


# PLAY 1:2 on a 2-step loop of 1/32s. The rig's sequences do not wrap by themselves (the tick's own loop state is not set up),
# so each loop is started here when the last one ends (loop start + 240 ticks: what the wrap does), from a loop start
# of 0 (cond.c counts loops from the loop start: a negative one is no timeline).
def from_zero(r):
    r.rebase(5, 0)


def wrap(r, b):
    q = r.seqs[5]
    base = struct.unpack("<q", r.uc.mem_read(q + 0x320 + 0x38, 8))[0]
    if r.tick_now() >= base + 240:
        r.rebase(5, base + 240)


ra, A = play({5: dict(mode=1, count=2, steplen=12, events=EAB)}, 280, prof=from_zero, each=wrap)
rb, B = play({5: dict(mode=1, step=0, count=2, steplen=12, events=written_out(EAB, 120))}, 280, prof=from_zero, each=wrap)
d = same(A, B)
check(f"PLAY 1:2: block for block the hits written out, each with PLAY 1:2 ({len(ons(A))} note-ons)", not d and len(ons(A)) == len(ons(B)),
      (d[:5], len(ons(A)), len(ons(B))))
byseq[5] = [(b, x[2]) for b, x in ons(A)]
groups = []
for b, k in byseq[5]:
    if k == 60:
        if groups and b - groups[-1][0] < 30:
            groups[-1][1] += 1
        else:
            groups.append([b, 1])
gaps = [g2[0] - g1[0] for g1, g2 in zip(groups, groups[1:])]
n62 = len([1 for _, k in byseq[5] if k == 62])
check(f"...1:2: the whole ratchet every other loop, nothing between ({[g[1] for g in groups]} at blocks {[g[0] for g in groups]}; "
      f"its plain x2 neighbour {n62} hits)", len(groups) >= 3 and all(g[1] == 4 for g in groups) and all(36 <= d <= 39 for d in gaps)
      and n62 >= 2 * (2 * len(groups) - 1), (groups, gaps, n62))

# Swing and the Groove moving under both
swings = [50, 58, 66, 75, 54, 71, 62, 99]


def swing_each(r, b):
    if b % 24 == 0:
        r.uc.mem_write(CLOCK + 0x148, struct.pack("<f", swings[b // 24 % len(swings)] / 100.0))
        r.s.setting(SETTINGS, 0x145, b // 24 % 4)


compare("KEYS / PADS, Swing and Groove changed every 24 blocks", {0: A1[0], 1: A1[1], 4: A1[4]}, {0: B1[0], 1: B1[1], 4: B1[4]}, 280,
        each=swing_each)

# chance: rand() as often as without the ratchets, the ratchet whole or not at all, on the same steps
evc = [(j * 960, 960, 60 + j % 5, 0, 50, 4, 0) for j in range(12)]
r0 = []


def same_seed(r):
    if not r0:
        r0.append(r.e.r32(RAND_STATE) & 0xFFFFFFFF)
    r.uc.mem_write(RAND_STATE, struct.pack("<I", r0[0]))
    r.rand_calls.clear()


rc_, C = play({0: dict(mode=1, count=12, events=[x[:5] + (0, 0) for x in evc])}, 280, prof=same_seed)
ra_, A = play({0: dict(mode=1, count=12, events=evc)}, 280, prof=same_seed)
na_, nc_ = sum(ra_.rand_calls.values()), sum(rc_.rand_calls.values())
keys_a, keys_c = [x[2] for _, x in ons(A)], [x[2] for _, x in ons(C)]
check(f"PLAY 50 %: rand() called as often as without the ratchets ({na_} / {nc_}), its state the same after",
      na_ == nc_ and ra_.e.r32(RAND_STATE) == rc_.e.r32(RAND_STATE) and na_ > 0, (na_, nc_))
check(f"...each ratchet plays its 4 hits exactly where the plain note plays ({len(keys_c)} of 12 steps), none where it "
      "does not", keys_a == [k for k in keys_c for _ in range(4)] and 0 < len(keys_c) < 12, (keys_a, keys_c))

# (c1) the ends of the PLAY % range, same seed: PLAY 1 % (cond 1, the lowest chance: hits 2..4 must not play where hit 1
# did not) and PLAY 99 %; the ratchet whole or not at all, on the plain note's steps
for cv in (1, 99):
    evc1 = [(j * 960, 960, 60 + j % 5, 0, cv, 4, 0) for j in range(12)]
    _, C1 = play({0: dict(mode=1, count=12, events=[x[:5] + (0, 0) for x in evc1])}, 280, prof=same_seed)
    _, A1c = play({0: dict(mode=1, count=12, events=evc1)}, 280, prof=same_seed)
    ka1, kc1 = [x[2] for _, x in ons(A1c)], [x[2] for _, x in ons(C1)]
    check(f"PLAY cond {cv}: each ratchet plays its 4 hits exactly where the plain note plays ({len(kc1)} of 12 steps), none "
          "where it does not", ka1 == [k for k in kc1 for _ in range(4)] and (len(kc1) < 12 if cv == 1 else len(kc1) > 0),
          (ka1, kc1))

# stop, restart (sequence 0), a jump (sequence 1): x8 over 2 steps, a hit every 4.7 blocks from block 47
ev = [(0, 2 * 960, 60, 0, 0, 8, 0), (4 * 960, 960, 62, 0, 0, 0, 0)]
rs = Rig(True)
rs.load(rs.build({0: dict(mode=1, count=8, events=ev), 1: dict(mode=1, count=8, events=[(t, n, p + 12, v, c, v2, ch) for (t, n, p, v, c, v2, ch) in ev])}, 300))
rs.start([0, 1])
q0, q1 = rs.seqs[0], rs.seqs[1]
run1 = rs.run(57)
n0, n1 = len(ons(run1, rs.ids.get(q0))), len(ons(run1, rs.ids.get(q1)))
rs.uc.mem_write(q0 + 0x58, b"\0")         # sequence 0 stopped: the tick does not call the player
base1 = struct.unpack("<q", rs.uc.mem_read(q1 + 0x320 + 0x38, 8))[0]
rs.uc.mem_write(q1 + 0x320 + 0x38, struct.pack("<q", base1 - 3 * T16))   # sequence 1's playhead jumps 3 steps on
mid = rs.run(20)
rs.uc.mem_write(q0 + 0x58, b"\1")
rs.rebase(0, rs.tick_now() + 600)         # sequence 0 started again from the top
run2 = rs.run(1)
used_after = rs.rt_used() if have else -1
run2 += rs.run(99)
s0 = [x for _, x in ons(mid + run2, rs.ids.get(q0)) if x[2] == 60]
s1 = [x for _, x in ons(mid + run2[:40], rs.ids.get(q1))]       # before its loop comes round again
check(f"stop mid-ratchet ({n0} of 8 hits played): nothing while stopped, the rest dropped at the restart, then the whole "
      "ratchet again", 0 < n0 < 8 and not ons(mid, rs.ids.get(q0)) and used_after == 0 and len(s0) == 8, (n0, used_after, len(s0)))
check(f"a jump mid-ratchet ({n1} of 8 hits played): the rest dropped, the next note plays", 1 < n1 < 8 and [x[2] for x in s1][:1] == [74]
      and 72 not in [x[2] for x in s1], (n1, s1))

# the cost, and the worst case: 16 sequences, x8 on every step, 1/32, 300 BPM, all aligned
md2 = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB | capstone.CS_MODE_MCLASS)


def profile(r):
    r.cost, r.rows = collections.Counter(), []
    ninfo, stack = {}, []
    own = {r.e.sym.get("rt_play_b2", 1) & ~1: "rt", r.e.sym.get("sm_play_b2", 1) & ~1: "sm"}

    r.sp_min = 1 << 32

    def onb(u, a, sz, d):
        if r.s.b.stage != "audio":
            return
        sp_ = u.reg_read(UC_ARM_REG_SP)
        if sp_ < r.sp_min:
            r.sp_min = sp_
        k = ninfo.get((a, sz))
        if k is None:
            k = ninfo[(a, sz)] = len(list(md2.disasm_lite(bytes(u.mem_read(a, sz)), a))) or 1
        while stack and stack[-1][1] == a:
            stack.pop()
        nm = own.get(a)
        if nm:
            stack.append((nm, u.reg_read(UC_ARM_REG_LR) & ~1))
            r.cost["n_" + nm] += 1
        r.cost["audio"] += k
        for n2 in set(n for n, _ in stack):
            r.cost[n2] += k
    r.uc.hook_add(UC_HOOK_BLOCK, onb)
    r.uc.ctl_flush_tb()


def per_block(r, b):
    if b >= 2:
        r.rows.append(dict(r.cost))
    r.cost.clear()


def avg(rows, k):
    return sum(x.get(k, 0) for x in rows) / max(1, len(rows))


def peak(rows, k):
    return max(x.get(k, 0) for x in rows)


rn, _ = play({k: dict(mode=1, events=[(j * 960, 960, 48 + k, 0, 0, 0, 0) for j in range(16)]) for k in range(16)}, 150, off=100,
             prof=profile, each=per_block)
per_call = avg(rn.rows, "rt") / max(1, avg(rn.rows, "n_rt"))
# ceilings: the 2.6 merge's code cost 180 a call, 3,360 in the heaviest block (its MOD test included, which 2.5's
# sm_play_b2 already paid: about 40 a call)
check(f"no ratchets, 16 sequences: bank 2's whole call (the MOD test and the look for a due ratchet) costs "
      f"{per_call:,.0f} instructions a player call (ceiling 105; audio {avg(rn.rows, 'audio'):,.0f} a block)",
      have and 0 < per_call <= 105 and avg(rn.rows, "n_rt") >= 16, per_call)
check(f"...the heaviest block: {peak(rn.rows, 'rt'):,} instructions in it for the 16 (ceiling 2,500: 0.24 % of a block "
      f"with the MOD test)", have and peak(rn.rows, "rt") <= 2_500, peak(rn.rows, "rt"))
for label, modes in (("PADS x8 + KEYS x8", [0] * 8 + [1] * 8), ("MIDI", [2] * 16)):
    def ch(k):
        return (0x100 | k) if modes[k] == 0 else 0

    def p(k):
        return 0 if modes[k] == 0 else 48 + k
    a = {k: dict(mode=modes[k], steplen=12, events=[(j * 960, 960, p(k), 0, 0, 8, ch(k)) for j in range(16)]) for k in range(16)}
    b = {k: dict(mode=modes[k], step=0, steplen=12, events=[(j * 120 + h * 15, 15, p(k), 0, 0, 0, ch(k)) for j in range(16) for h in range(8)])
         for k in range(16)}
    ra, A = play(a, 170, off=100, prof=profile, each=per_block)
    rb, B = play(b, 170, off=100, prof=profile, each=per_block)
    da, db = ra.drops_rel(), rb.drops_rel()
    note_drops = {k: v for k, v in da.items() if k[1] in NOTE_MSGS}
    print(f"     worst case, {label}: audio {avg(ra.rows, 'audio'):,.0f} (peak {peak(ra.rows, 'audio'):,}) instructions a block with "
          f"the ratchets, {avg(rb.rows, 'audio'):,.0f} (peak {peak(rb.rows, 'audio'):,}) written out; note-ons {len(ons(A))} / {len(ons(B))}")
    if label != "MIDI":
        d = same(A, B)
        check(f"worst case, {label} (16 sequences x8, 1/32, 300 BPM, aligned): the written-out notes' output block for "
              f"block, {len(ons(A))} note-ons, no note message dropped", not d and not note_drops and len(ons(A)) == 16 * 128,
              (d[:5], note_drops, len(ons(A))))
    else:
        stock_drops = {k: v for k, v in db.items() if k[1] in NOTE_MSGS}
        check(f"worst case, MIDI: no MIDI / note message dropped from any queue (written out, the notes overflow the app "
              f"queue: {sum(stock_drops.values())} dropped); the hits that found it full waited, or were dropped a step late "
              f"({len(ons(B)) - len(ons(A))} of {len(ons(B))}; at least 1,890 of the 2,048 play)",
              not note_drops and len(ons(A)) >= 1_890 and len(ons(B)) == 16 * 128,
              (note_drops, stock_drops, len(ons(A)), len(ons(B))))
    deeper = rb.sp_min - ra.sp_min
    check(f"...{label}: the audio task's deepest stack {ra.s.audio_sp - ra.sp_min:,} B with the ratchets, "
          f"{rb.s.audio_sp - rb.sp_min:,} B written out ({deeper:+} B: rt_play_b2 16 + rt_play 56 + merge 144 between "
          "seq_play and the player)", deeper <= 256, deeper)
    # ceiling: on average within 5 % of the written-out notes; the peak block within 0.8 % of an audio block's budget
    # (8,400 of ~1.06 M instructions; measured +7,268 PADS / KEYS, +6,948 MIDI) of theirs (MIDI: a hit that waited for
    # the queue lands in a later block, so a block can hold more notes than the written-out ones ever put in one)
    check(f"...{label}: the audio task's instructions a block with the ratchets: average within 5 % of the written-out "
          f"notes' ({avg(ra.rows, 'audio') / avg(rb.rows, 'audio') - 1:+.1%}), peak within 8,400 of theirs "
          f"({peak(ra.rows, 'audio') - peak(rb.rows, 'audio'):+,})",
          avg(ra.rows, "audio") <= 1.05 * avg(rb.rows, "audio") and peak(ra.rows, "audio") <= peak(rb.rows, "audio") + 8_400,
          (avg(ra.rows, "audio"), avg(rb.rows, "audio"), peak(ra.rows, "audio"), peak(rb.rows, "audio")))

# Stale entries: sequence 0 stopped (its player no longer called) and sequence 2 turned MOD, each mid-way through a
# chord of 12 x8 notes (24 entries: the table full); sequence 1 (x4, one note a step, starting 3 steps later) still
# plays every hit of its ratchets, and the dead entries are gone once it needed one.
chord0 = [(0, 2 * 960, 40 + j, 0, 0, 8, 0) for j in range(12)]
chord2 = [(0, 2 * 960, 70 + j, 0, 0, 8, 0) for j in range(12)]
one4 = [(j * 960, 960, 100, 0, 0, 4, 0) for j in range(8)]
rz = Rig(True)
rz.load(rz.build({0: dict(mode=1, count=8, events=chord0), 1: dict(mode=1, count=8, events=one4),
                  2: dict(mode=1, count=8, events=chord2)}, 300))
rz.start([0, 1, 2], 600)
b1 = rz.tick_now() + 600 + 3 * 240
rz.rebase(1, b1)
za = rz.run(50)
full = bin(rz.rt_used()).count("1") if have else -1
rz.uc.mem_write(rz.seqs[0] + 0x58, b"\0")
mm = rz.j3() + J3["J3_STEPMOD"]
rz.uc.mem_write(mm, struct.pack("<I", (rz.e.r32(mm) & 0xFFFFFFFF) | 1 << 2))
zb = rz.run(150)
t_end = rz.tick_now()
hits1 = sorted(b1 + j * 240 + k * 60 for j in range(8) for k in range(4))
lo, hi = len([t for t in hits1 if t < t_end - 13]), len([t for t in hits1 if t < t_end])
got1 = [x[2] for _, x in ons(za + zb, rz.ids.get(rz.seqs[1]))]
left = bin(rz.rt_used()).count("1") if have else -1
check(f"stale entries: the table full ({full} of 24) with a stopped and a MOD-switched sequence's ratchets; another "
      f"sequence's x4 notes still play every hit ({len(got1)} note-ons, {lo}..{hi} due), {left} entries in use after",
      full == 24 and lo <= len(got1) <= hi and set(got1) == {100} and lo >= 16 and left <= 1, (full, len(got1), lo, hi, left))

# PLAY 50 % with rolls ON the boundary: rand() % 100 == 50 plays (the player's `<=`), so the whole ratchet plays there.
# Seed 27: the 12 rolls are 50 98 83 48 41 48 1 24 50 44 81 10 (two on the boundary). The rolls are read where the
# player's condition makes them (rand() called from 0x0805d51e, through cond.c's tail call).
ROLL_LR = 0x0805D522
rolls = []


def seed27(r):
    r.uc.mem_write(RAND_STATE, struct.pack("<I", 27))

    def on_roll(u_, a_, sz, d):
        if (u_.reg_read(UC_ARM_REG_LR) & ~1) == ROLL_LR:
            st = r.e.r32(RAND_STATE) & 0xFFFFFFFF
            rolls.append(((st * 0x41C64E6D + 0x3039) & 0xFFFFFFFF) >> 16 & 0x7FFF)
    r.uc.hook_add(UC_HOOK_CODE, on_roll, begin=RAND, end=RAND)
    r.uc.ctl_flush_tb()


evb = [(j * 960, 960, 60 + j % 5, 0, 50, 4, 0) for j in range(12)]
rb_, Bd = play({0: dict(mode=1, count=12, events=evb)}, 280, prof=seed27)
want = [60 + j % 5 for j, v in enumerate(rolls) if v % 100 <= 50 for _ in range(4)]
keys_b = [x[2] for _, x in ons(Bd)]
check(f"PLAY 50 %, rolls on the boundary ({[v % 100 for v in rolls]}): each ratchet plays all 4 hits exactly where its "
      f"roll plays (% 100 <= 50), none elsewhere ({len(keys_b)} note-ons)",
      len(rolls) == 12 and sum(1 for v in rolls if v % 100 == 50) >= 2 and keys_b == want, (rolls, keys_b, want))

# PLAY 1:2 with a loop start that is not a multiple of the loop length (130: cond.c counts loops from the loop start,
# rounded, so the loops change parity against a floor), and tick-mode spans that n does not divide (hit k at
# round(k x L / n)): 250 x4, 100 x8, 70 x4, 90 x8, 125 x2, at gate 100 %. Both against the hits written out.
EVN = [(0, 250, 60, 0, 0, 4, 0), (480, 100, 62, 0, 0, 8, 0), (960, 70, 64, 0, 0, 4, 0), (1200, 90, 65, 0, 0, 8, 0),
       (1440, 125, 67, 0, 0, 2, 0)]
WN = sorted([(t + (k * n + v2 // 2) // v2, n // v2, p, v, c, 0, ch) for (t, n, p, v, c, v2, ch) in EVN for k in range(v2)],
            key=lambda x: x[0])


def from_130(r):
    r.rebase(5, 130)


ra, A = play({5: dict(mode=1, count=2, steplen=12, events=EAB), 9: dict(mode=1, step=0, count=8, events=EVN)}, 280,
             prof=from_130, each=wrap)
rb, B = play({5: dict(mode=1, step=0, count=2, steplen=12, events=written_out(EAB, 120)),
              9: dict(mode=1, step=0, count=8, events=WN)}, 280, prof=from_130, each=wrap)
d = same(A, B)
n5 = len([1 for _, x in ons(A, ra.ids.get(ra.seqs[5]))])
n9 = len([1 for _, x in ons(A, ra.ids.get(ra.seqs[9]))])
check(f"PLAY 1:2 from loop start 130, and tick-mode spans 250 x4 / 100 x8 / 70 x4 / 90 x8 / 125 x2: block for block the "
      f"hits written out ({n5} + {n9} note-ons)", not d and len(ons(A)) == len(ons(B)) and n5 > 0 and n9 == 26,
      (d[:5], len(ons(A)), len(ons(B)), n9))

# ---- 2b. paths the cases above do not reach (each case fails if its path is broken)
# (a) The table full when a ratchet needs an entry, the entries' sequence called AFTER the one that needs it in the tick:
# that sequence played the last block, so its entries end exactly at this block's start; they are live (its call is
# still to come) and must stay. Sequence 1: a chord of 24 x8 notes over 2 steps (24 entries: the table full);
# sequence 0 (called first): x4 notes, one a step, from step 1 of the chord. Every chord hit plays (24 keys x 8), the
# x4 note that found the table full plays as one plain note, the ones after it (the chord over) play all 4 hits.
chord_a = [(0, 2 * 960, 40 + j, 0, 0, 8, 0) for j in range(24)]
four_a = [(j * 960, 960, 100, 0, 0, 4, 0) for j in range(8)]
rq = Rig(True)
rq.load(rq.build({0: dict(mode=1, count=8, events=four_a), 1: dict(mode=1, count=8, events=chord_a)}, 300))
rq.start([0, 1], 600)
t_a = rq.tick_now() + 600 + 240
rq.rebase(0, t_a)
ticks_a = []
pa = rq.run(120, lambda b: ticks_a.append(rq.tick_now()))
ticks_a.append(rq.tick_now())
kc = collections.Counter(x[2] for _, x in ons(pa, rq.ids.get(rq.seqs[1])))
st_a = collections.Counter((ticks_a[b + 1] - 1 - t_a) // 240 for b, _ in ons(pa, rq.ids.get(rq.seqs[0])))
full_steps = len([j for j in range(8) if t_a + 240 * j + 180 < ticks_a[-1] - 13])
want_a = {j: (1 if j == 0 else 4) for j in range(full_steps)}
check(f"table full, the live entries' sequence called after the one needing an entry: every chord hit plays ({sum(kc.values())} "
      f"of 24 keys x 8), the x4 note finding the table full plays plain, the next ones whole (hits a step {dict(sorted(st_a.items()))})",
      kc == {40 + j: 8 for j in range(24)} and full_steps >= 3 and all(st_a.get(j) == v for j, v in want_a.items())
      and min(st_a) >= 0, (dict(kc), dict(st_a), full_steps))

# (a2) The same with the needing call split (a > 0). FUN_0805d8c4 calls the player more than once in a block when a
# sequence's loop end (seq + 0x28) or a queued pattern (seq + 0xc24, its time at + 0x30) falls inside it: r3 = the
# samples up to there (0x0805d93e..0x0805d970), r2 = the samples already played (sb, += r6 at 0x0805d9d0), so a later
# call has a > 0. The rig's sequences do not wrap by themselves, so sequence 0's call in the block of its first x4 note
# is made the tail of such a split here (a = 1, b = the block less 1; nothing of sequence 0 is due in that first
# sample). The live entries (sequence 1, called after) end at the block's start, not at clock + a: they stay, the x4
# note plays plain, every chord hit plays.
rq2 = Rig(True)
rq2.load(rq2.build({0: dict(mode=1, count=8, events=four_a), 1: dict(mode=1, count=8, events=chord_a)}, 300))
rq2.start([0, 1], 600)
t_a2 = rq2.tick_now() + 600 + 240
rq2.rebase(0, t_a2)
q0a2 = rq2.seqs[0]
st_a2 = dict(split=False, done=0, blocks=[])


def split_call(u, addr, sz, d):
    if st_a2["split"] and u.reg_read(UC_ARM_REG_R0) == q0a2 and u.reg_read(UC_ARM_REG_R2) == 0:
        u.reg_write(UC_ARM_REG_R2, 1)
        u.reg_write(UC_ARM_REG_R3, u.reg_read(UC_ARM_REG_R3) - 1)
        st_a2["done"] += 1


rq2.uc.hook_add(UC_HOOK_CODE, split_call, begin=syms["seq_play"] & ~1, end=syms["seq_play"] & ~1)
rq2.uc.ctl_flush_tb()
ticks_a2 = []


def each_a2(b):
    t = rq2.tick_now()
    ticks_a2.append(t)
    st_a2["split"] = not st_a2["done"] and t + 13 > t_a2      # a block is 12.8 ticks at 300 BPM
    if st_a2["split"]:
        st_a2["blocks"].append(b)


pa2 = rq2.run(120, each_a2)
ticks_a2.append(rq2.tick_now())
kc2 = collections.Counter(x[2] for _, x in ons(pa2, rq2.ids.get(rq2.seqs[1])))
o0a2 = ons(pa2, rq2.ids.get(q0a2))
sta2 = collections.Counter((ticks_a2[b + 1] - 1 - t_a2) // 240 for b, _ in o0a2)
full2 = len([j for j in range(8) if t_a2 + 240 * j + 180 < ticks_a2[-1] - 13])
check(f"table full, the needing call split (a = 1, block {st_a2['blocks']}): every chord hit plays ({sum(kc2.values())} of 24 "
      f"keys x 8), the x4 note finding the table full plays plain, the next ones whole (hits a step {dict(sorted(sta2.items()))})",
      st_a2["done"] == 1 and o0a2[:1] and o0a2[0][0] == st_a2["blocks"][0] and kc2 == {40 + j: 8 for j in range(24)}
      and full2 >= 3 and all(sta2.get(j) == (1 if j == 0 else 4) for j in range(full2)) and min(sta2) >= 0,
      (dict(kc2), dict(sta2), full2, st_a2, o0a2[:1]))

# (b) A plain note and an x4 note on the same step, the plain one listed first: the player's next note is plain and
# the ratchet is the one after it. PADS, KEYS and MIDI, against the hits written out.
ev_b = []
for j in range(4):
    ev_b += [(2 * j * 960, 960, 60, 0, 0, 0, 0), (2 * j * 960, 960, 72, 0, 0, 4, 0)]
pads_b = [(t, n, 0, v, c, v2, 0x100 | (p % 16)) for (t, n, p, v, c, v2, ch) in ev_b]
SB = {0: dict(mode=1, count=8, events=ev_b), 1: dict(mode=0, count=8, events=pads_b), 2: dict(mode=2, count=8, events=ev_b)}
WB = {k: dict(v, step=0, events=written_out(v["events"], 240)) for k, v in SB.items()}
A_b, _, rb_b, _ = compare("a plain note listed before an x4 note on the same step, KEYS / PADS / MIDI", SB, WB, 200)
order_b, n_b = [], []
for k in SB:
    q_ = rb_b.seqs[k]
    lst_ = rb_b.e.r32(q_ + 0x320 + 0xC) & 0xFFFFFFFF
    pl_ = rb_b.e.r32(rb_b.e.r32(q_ + 0x320 + 0x1C) & 0xFFFFFFFF) & 0xFFFFFFFF
    hs = [struct.unpack("<H", rb_b.uc.mem_read(lst_ + 2 * i, 2))[0] & 0x3FFF for i in range(rb_b.e.r32(q_ + 0x320 + 0x10))]
    order_b.append([rb_b.e.r32(pl_ + h * 0x18 + 0x14) & 0xFFFFFFFF for h in hs])
    n_b.append(len(ons(A_b, rb_b.ids.get(q_))))
check(f"...each sequence lists the plain note first ({order_b[0]}) and plays 4 x (1 + 4) = 20 note-ons ({n_b})",
      all(o == [0, 4] * 4 for o in order_b) and n_b == [20, 20, 20], (order_b, n_b))

# (c) Step Len modulated (a modulation slot on it: FUN_0805cac0 adds FUN_0806fbd8's sum, here +2 Step Lens, so 1/16
# plays as 1/32: 120 ticks): the ratchets follow the modulated step, against the hits written out at 120 ticks a step.
# The slot's sum is set by hooking FUN_0806fbd8 for the sequences' Step Len slot list (seq + 0x2ac).
MOD_SUM = 0x0806FBD8


def steplen_plus2(r):
    lists = {r.seqs[k] + 0x2AC for k in r.started}

    def on_mod(u, a_, sz, d):
        if u.reg_read(UC_ARM_REG_R0) in lists:
            u.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", 2.0001 / 15))[0])
            u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    r.uc.hook_add(UC_HOOK_CODE, on_mod, begin=MOD_SUM, end=MOD_SUM)
    r.uc.ctl_flush_tb()
    for q_ in lists:
        r.uc.mem_write(q_ + 0x24, struct.pack("<I", 1))


ev_c = [(j * 960, 960, 60 + j, 0, 0, (4, 2, 8, 4)[j % 4], 0) for j in range(8)]
pads_c = [(t, n, 0, v, c, v2, 0x100 | (p % 16)) for (t, n, p, v, c, v2, ch) in ev_c]
SC = {0: dict(mode=1, count=8, events=ev_c), 1: dict(mode=0, count=8, events=pads_c), 2: dict(mode=2, count=8, events=ev_c)}
WC = {k: dict(v, step=0, events=written_out(v["events"], 120)) for k, v in SC.items()}
ra_c, A_c = play(SC, 200, prof=steplen_plus2)
rb_c, B_c = play(WC, 200, prof=steplen_plus2)
d_c = same(A_c, B_c)
n_c = len(ons(A_c))
check(f"Step Len modulated (+2: 1/16 plays as 1/32), KEYS / PADS / MIDI, x4 / x2 / x8: block for block the hits written out at "
      f"120 ticks a step ({n_c} note-ons, {len(ons(B_c))} written out)", not d_c and n_c == len(ons(B_c)) == 3 * 36,
      (d_c[:5], n_c, len(ons(B_c))))

# (d) A:B conditions other than 1:2, on 2-step loops of 1/32s wrapped as in the 1:2 case, every hit written out with the
# same PLAY: 8:8 (134, the last A:B condition: the player's `cond > 134` test) plays the whole ratchet on loop 8 only
# (here the 8th loop, from loop start 0), nothing on loops 1..7; 2:2 (101) on every second loop.
def wrap_seqs(ks, loop=240):
    def each(r, b):
        for k in ks:
            q = r.seqs[k]
            base = struct.unpack("<q", r.uc.mem_read(q + 0x320 + 0x38, 8))[0]
            if r.tick_now() >= base + loop:
                r.rebase(k, base + loop)
    return each


def from_zero_all(r):
    for k in r.started:
        r.rebase(k, 0)


SD = {5: dict(mode=1, count=2, steplen=12, events=[(0, 960, 60, 0, 134, 4, 0), (960, 960, 62, 0, 0, 2, 0)]),
      6: dict(mode=1, count=2, steplen=12, events=[(0, 960, 67, 0, 101, 4, 0), (960, 960, 69, 0, 0, 2, 0)])}
WD = {k: dict(v, step=0, events=written_out(v["events"], 120)) for k, v in SD.items()}
ra_d, A_d = play(SD, 280, prof=from_zero_all, each=wrap_seqs(SD))
rb_d, B_d = play(WD, 280, prof=from_zero_all, each=wrap_seqs(SD))
d_d = same(A_d, B_d)
kd = collections.Counter(x[2] for _, x in ons(A_d))
g67 = sorted({b for b, x in ons(A_d) if x[2] == 67})
check(f"PLAY 8:8 and 2:2 (x4, plain-cond x2 neighbours): block for block the hits written out, each with its PLAY "
      f"({len(ons(A_d))} note-ons, {len(ons(B_d))} written out; keys {dict(sorted(kd.items()))})",
      not d_d and len(ons(A_d)) == len(ons(B_d)) and kd[60] == 4 and kd[62] >= 28 and kd[67] >= 12 and kd[67] % 4 == 0
      and kd[69] >= 28, (d_d[:5], len(ons(A_d)), len(ons(B_d)), dict(kd)))
b60 = [b for b, x in ons(A_d) if x[2] == 60]
check(f"...8:8: the whole ratchet once, on the 8th loop (a loop is 18.75 blocks: blocks {b60}), nothing on loops 1..7 or 9..",
      len(b60) == 4 and 7 * 18 <= min(b60) < 8 * 19 and max(b60) - min(b60) < 19, b60)

# (e) An ALWAYS note on the same step as an A:B ratchet, listed before it: its note-on is already in the app queue when
# the ratchet's hit 1 is called, and on the ratchet's off loops it must stay silent. KEYS: ALWAYS x4 + 2:2 x4; PADS:
# ALWAYS plain + 1:2 x4; MIDI: ALWAYS x2 + 2:2 x4. Against the hits written out, each with its PLAY.
SE = {0: dict(mode=1, count=2, steplen=12, events=[(0, 960, 60, 0, 0, 4, 0), (0, 960, 64, 0, 101, 4, 0)]),
      1: dict(mode=0, count=2, steplen=12, events=[(0, 960, 0, 0, 0, 0, 0x100 | 12), (0, 960, 0, 0, 100, 4, 0x100 | 0)]),
      2: dict(mode=2, count=2, steplen=12, events=[(0, 960, 60, 0, 0, 2, 0), (0, 960, 64, 0, 101, 4, 0)])}
WE = {k: dict(v, step=0, events=written_out(v["events"], 120)) for k, v in SE.items()}
ra_e, A_e = play(SE, 280, prof=from_zero_all, each=wrap_seqs(SE))
rb_e, B_e = play(WE, 280, prof=from_zero_all, each=wrap_seqs(SE))
d_e = same(A_e, B_e)
order_e, n_e = [], []
for k in SE:
    q_ = ra_e.seqs[k]
    lst_ = ra_e.e.r32(q_ + 0x320 + 0xC) & 0xFFFFFFFF
    pl_ = ra_e.e.r32(ra_e.e.r32(q_ + 0x320 + 0x1C) & 0xFFFFFFFF) & 0xFFFFFFFF
    hs = [struct.unpack("<H", ra_e.uc.mem_read(lst_ + 2 * i, 2))[0] & 0x3FFF for i in range(ra_e.e.r32(q_ + 0x320 + 0x10))]
    order_e.append([ra_e.uc.mem_read(pl_ + h * 0x18 + 1, 1)[0] for h in hs])
    n_e.append(dict(sorted(collections.Counter(x[2] for _, x in ons(A_e, ra_e.ids.get(q_))).items())))
check(f"an ALWAYS note listed before an A:B ratchet on the same step, KEYS / PADS / MIDI: block for block the hits "
      f"written out ({len(ons(A_e))} note-ons, {len(ons(B_e))} written out)",
      not d_e and len(ons(A_e)) == len(ons(B_e)) > 0, (d_e[:5], len(ons(A_e)), len(ons(B_e))))
L_e = n_e[0].get(60, 0) // 4
check(f"...each lists the ALWAYS note first (PLAY {order_e}); over {L_e} loops the ALWAYS notes play every loop, the 2:2 "
      f"ratchets 4 hits on the even loops, the 1:2 one on the odd loops, nothing between ({n_e})",
      order_e == [[0, 101], [0, 100], [0, 101]] and L_e >= 14 and n_e[0] == {60: 4 * L_e, 64: 4 * (L_e // 2)}
      and n_e[1] == {0: L_e + 4 * ((L_e + 1) // 2)} and n_e[2] == {60: 2 * L_e, 64: 4 * (L_e // 2)}, (order_e, n_e))

# (f) Step Mode off: an ALWAYS plain note at tick 0, then a 1:2 x4 ratchet at tick 13, one block later, on a wrapped
# 240-tick loop. On the ratchet's off loops hit 1 posts nothing in its call, while the app queue's first slot still
# holds the plain note's note-on from the block before (the queue is emptied, not cleared): the scan must stop at the
# count and take hit 1 as silent. KEYS (two sequences: 0/13 and 100/115), MIDI and PADS, against the hits written out.
def ticks_out(evs):
    return sorted([(t + (k * n + h // 2) // h, n // h, p, v, c, 0, ch) for (t, n, p, v, c, v2, ch) in evs
                   for h in [v2 if v2 in (2, 4, 8) else 1] for k in range(h)], key=lambda x: x[0])


SF = {0: dict(mode=1, step=0, count=2, steplen=12, events=[(0, 60, 60, 0, 0, 0, 0), (13, 120, 64, 0, 100, 4, 0)]),
      5: dict(mode=1, step=0, count=2, steplen=12, events=[(100, 60, 67, 0, 0, 0, 0), (115, 120, 71, 0, 100, 4, 0)]),
      2: dict(mode=2, step=0, count=2, steplen=12, events=[(0, 60, 48, 0, 0, 0, 0), (13, 120, 52, 0, 100, 4, 0)]),
      1: dict(mode=0, step=0, count=2, steplen=12, events=[(0, 60, 0, 0, 0, 0, 0x100 | 3), (13, 120, 0, 0, 100, 4, 0x100 | 0)])}
WF = {k: dict(v, events=ticks_out(v["events"])) for k, v in SF.items()}
ra_f, A_f = play(SF, 200, prof=from_zero_all, each=wrap_seqs(SF))
rb_f, B_f = play(WF, 200, prof=from_zero_all, each=wrap_seqs(SF))
d_f = same(A_f, B_f)
n_f = {k: dict(sorted(collections.Counter(x[2] for _, x in ons(A_f, ra_f.ids.get(ra_f.seqs[k]))).items())) for k in SF}
w_f = {k: dict(sorted(collections.Counter(x[2] for _, x in ons(B_f, rb_f.ids.get(rb_f.seqs[k]))).items())) for k in SF}
check(f"Step Mode off, an ALWAYS note one block before a 1:2 x4 ratchet, KEYS x2 / MIDI / PADS: block for block the hits "
      f"written out ({len(ons(A_f))} note-ons, {len(ons(B_f))} written out)",
      not d_f and len(ons(A_f)) == len(ons(B_f)) > 0, (d_f[:5], len(ons(A_f)), len(ons(B_f))))
L_f = n_f[0].get(60, 0)
check(f"...over {L_f} loops each plain note plays every loop, each ratchet 4 hits on the odd loops only (keys {n_f}, "
      f"written out {w_f})",
      n_f == w_f and L_f >= 10 and n_f[0] == {60: L_f, 64: 4 * ((L_f + 1) // 2)} and n_f[2] == {48: L_f, 52: 4 * ((L_f + 1) // 2)}
      and n_f[1] == {0: L_f + 4 * ((L_f + 1) // 2)} and n_f[5].get(67, 0) >= L_f - 1 and 0 < n_f[5].get(71, 0) <= 4 * ((L_f + 1) // 2),
      (n_f, w_f))

# (g) An ALWAYS ratchet whose hit 1 finds the app queue full (64: FUN_0804f504 drops that note-on; the voice still
# plays): it has no condition, so its later hits play all the same, as the written-out notes do. KEYS x4 on a wrapped
# 240-tick loop; the app queue's count is set to 64 before the block where every third loop starts.
def full_every3(ks, loop=240):
    w, n = wrap_seqs(ks, loop), [0]

    def each(r, b):
        q = r.seqs[ks[0]]
        base = struct.unpack("<q", r.uc.mem_read(q + 0x320 + 0x38, 8))[0]
        w(r, b)
        if struct.unpack("<q", r.uc.mem_read(q + 0x320 + 0x38, 8))[0] != base:
            n[0] += 1
            if n[0] % 3 == 1:
                r.uc.mem_write(E_QUEUES + Q_APP + 0x600, struct.pack("<I", 64))
    return each


SG = {0: dict(mode=1, count=2, steplen=12, events=[(0, 960, 60, 0, 0, 4, 0), (960, 960, 62, 0, 0, 0, 0)])}
WG = {k: dict(v, step=0, events=written_out(v["events"], 120)) for k, v in SG.items()}
ra_g, A_g = play(SG, 200, prof=from_zero_all, each=full_every3([0]))
rb_g, B_g = play(WG, 200, prof=from_zero_all, each=full_every3([0]))
d_g = same(A_g, B_g)
n_g = dict(sorted(collections.Counter(x[2] for _, x in ons(A_g)).items()))
full_g = ra_g.drops_rel().get((Q_APP, 0x11), 0)                 # note-ons the full queue dropped
check(f"an ALWAYS x4 ratchet whose hit 1 finds the app queue full: block for block the hits written out, every hit "
      f"played on every loop ({len(ons(A_g))} note-ons, {len(ons(B_g))} written out; keys {n_g}; {full_g} note-ons dropped)",
      not d_g and len(ons(A_g)) == len(ons(B_g)) and n_g.get(62, 0) >= 10 and n_g.get(60, 0) == 4 * n_g[62] and full_g >= 3,
      (d_g[:5], len(ons(A_g)), len(ons(B_g)), n_g, full_g))

# (h) The playing pattern changed mid-ratchet (seq + 0xc20 pointed at another pattern state, here a copy of the playing
# one in the sequence's 4th pattern slot): the pending hits are dropped, the notes of the new pattern play.
rh = Rig(True)
rh.load(rh.build({0: dict(mode=1, count=8, events=[(0, 2 * 960, 60, 0, 0, 8, 0), (4 * 960, 960, 62, 0, 0, 0, 0)])}, 300))
rh.start([0])
qh = rh.seqs[0]
h1 = rh.run(57)
nh = len([1 for _, x in ons(h1) if x[2] == 60])
alt = qh + 0x320 + 3 * 0x240
rh.uc.mem_write(alt, bytes(rh.uc.mem_read(qh + 0x320, 0x240)))
rh.uc.mem_write(qh + 0xC20, struct.pack("<I", alt))
h2 = rh.run(90)
kh = [x[2] for _, x in ons(h2)]
check(f"the playing pattern changed mid-ratchet ({nh} of 8 hits played): the rest dropped, the next note plays ({kh})",
      0 < nh < 8 and kh == [62], (nh, kh))

# (i) A hit due on the same tick as the next stock note (Step Mode off: an x2 note of 240 ticks, its hit 2 at 120, and a
# plain note at 120 on another key / pad; and an x4 note only 4 ticks long: 4 hits of 1 tick), KEYS / PADS / MIDI,
# against the hits written out.
SI = {0: dict(mode=1, step=0, count=4, events=[(0, 240, 60, 0, 0, 2, 0), (120, 120, 64, 0, 0, 0, 0), (480, 240, 67, 0, 0, 4, 0),
                                               (540, 60, 71, 0, 0, 0, 0), (600, 60, 72, 0, 0, 0, 0), (720, 4, 74, 0, 0, 4, 0)]),
      1: dict(mode=0, step=0, count=4, events=[(0, 240, 0, 0, 0, 2, 0x100 | 1), (120, 120, 0, 0, 0, 0, 0x100 | 5),
                                               (480, 240, 0, 0, 0, 4, 0x100 | 9), (540, 60, 0, 0, 0, 0, 0x100 | 13)]),
      2: dict(mode=2, step=0, count=4, events=[(0, 240, 48, 0, 0, 2, 0), (120, 120, 52, 0, 0, 0, 0), (480, 240, 55, 0, 0, 4, 0),
                                               (540, 60, 59, 0, 0, 0, 0)])}
# the written-out notes list a stock note before a hit on the same tick (the player's order: a stock note first)
WI = {k: dict(v, events=sorted([(t + (j * n + h // 2) // h, n // h, p, vl, c, 0, ch, j > 0) for (t, n, p, vl, c, v2, ch) in v["events"]
                                for h in [v2 if v2 in (2, 4, 8) else 1] for j in range(h)], key=lambda x: (x[0], x[7])))
      for k, v in SI.items()}
WI = {k: dict(v, events=[x[:7] for x in v["events"]]) for k, v in WI.items()}
compare("a hit on the same tick as the next stock note, KEYS / PADS / MIDI", SI, WI, 200)

# (j) Hits that waited more than one step for the queues are dropped, not played late: an x8 note at 1/32 (a hit every
# 15 ticks), the app queue's count held at RT_QMAX (48) for 14 blocks from the block after its hit 1 (179 ticks > the
# step's 120); the next x8 note plays all 8.
rj = Rig(True)
rj.load(rj.build({0: dict(mode=1, count=8, steplen=12, events=[(0, 960, 60, 0, 0, 8, 0), (4 * 960, 960, 62, 0, 0, 8, 0)])}, 300))
rj.start([0])
pj, j0 = [], None
for b_ in range(140):
    hold = j0 is not None and b_ <= j0 + 14
    pj += rj.run(1, (lambda b: rj.uc.mem_write(E_QUEUES + Q_APP + 0x600, struct.pack("<I", 48))) if hold else None)
    if j0 is None and any(x[0] == "on" and x[2] == 60 for x in pj[-1][1]):
        j0 = b_
kj = collections.Counter(x[2] for _, x in ons(pj))
check(f"hits that waited more than a step for the queues are dropped ({kj[60]} of 8 played), the next x8 note plays "
      f"all 8 ({kj[62]})", 1 <= kj[60] < 8 and kj[62] == 8, dict(kj))

# (j2) The same with the broadcast queue (e + 4) held at RT_QMAX (48) instead of the app queue: a hit waits for either.
rj = Rig(True)
rj.load(rj.build({0: dict(mode=1, count=8, steplen=12, events=[(0, 960, 60, 0, 0, 8, 0), (4 * 960, 960, 62, 0, 0, 8, 0)])}, 300))
rj.start([0])
pj, j0 = [], None
for b_ in range(140):
    hold = j0 is not None and b_ <= j0 + 14
    pj += rj.run(1, (lambda b: rj.uc.mem_write(E_QUEUES + 0x4 + 0x600, struct.pack("<I", 48))) if hold else None)
    if j0 is None and any(x[0] == "on" and x[2] == 60 for x in pj[-1][1]):
        j0 = b_
kj = collections.Counter(x[2] for _, x in ons(pj))
check(f"broadcast queue held at 48: hits that waited more than a step are dropped ({kj[60]} of 8 played), the next x8 "
      f"note plays all 8 ({kj[62]})", 1 <= kj[60] < 8 and kj[62] == 8, dict(kj))

# (j3) The broadcast queue at exactly RT_QMAX (48) as the merge reads it: (j2) writes 48 before the block, but earlier
# posts in the block raise it before merge() looks. Here it is written at merge()'s entry while held: hits wait at
# exactly 48 (at 47 all 8 play), then drop; the next x8 note plays all 8.
rj = Rig(True)
rj.load(rj.build({0: dict(mode=1, count=8, steplen=12, events=[(0, 960, 60, 0, 0, 8, 0), (4 * 960, 960, 62, 0, 0, 8, 0)])}, 300))
rj.start([0])
stj3 = dict(hold=False, at48=0)


def bcast_at_merge(u, addr, sz, d):
    if stj3["hold"]:
        u.mem_write(E_QUEUES + 0x4 + 0x600, struct.pack("<I", 48))
        stj3["at48"] += 1


rj.uc.hook_add(UC_HOOK_CODE, bcast_at_merge, begin=syms["merge"] & ~1, end=syms["merge"] & ~1)
rj.uc.ctl_flush_tb()
pj, j0 = [], None
for b_ in range(140):
    stj3["hold"] = j0 is not None and b_ <= j0 + 14
    pj += rj.run(1)
    if j0 is None and any(x[0] == "on" and x[2] == 60 for x in pj[-1][1]):
        j0 = b_
kj = collections.Counter(x[2] for _, x in ons(pj))
check(f"broadcast queue at exactly 48 as the merge reads it ({stj3['at48']} merges): hits wait, then drop ({kj[60]} of 8 "
      f"played), the next x8 note plays all 8 ({kj[62]})", stj3["at48"] > 0 and 1 <= kj[60] < 8 and kj[62] == 8, dict(kj))

# (k) Two pending ratchets of one sequence tied, their table entries against their start order (Step Mode off):
# C x2 at 0 (L 200: hits 0, 100) takes entry 0; A x4 at 20 (L 960: 20, 260, 500, 740) takes entry 1; C ends (entry 0
# free); B x4 at 260 (L 960: 260, 500, 740, 980) takes entry 0. At 500 and 740 A's hit comes first (it started first),
# though B holds the lower entry. KEYS / PADS / MIDI, against the hits written out in that order.
EK = [(0, 200, 50, 0, 0, 2, 0), (20, 960, 60, 0, 0, 4, 0), (260, 960, 64, 0, 0, 4, 0)]
SK = {0: dict(mode=1, step=0, count=8, events=EK), 2: dict(mode=2, step=0, count=8, events=EK),
      1: dict(mode=0, step=0, count=8, events=[(t, n, 0, v, c, v2, 0x100 | (3 + i)) for i, (t, n, p, v, c, v2, ch) in enumerate(EK)])}
WK = {k: dict(v, events=sorted([(t + (j * n + h // 2) // h, n // h, p, vl, c, 0, ch, j > 0) for (t, n, p, vl, c, v2, ch) in v["events"]
                                for h in [v2 if v2 in (2, 4, 8) else 1] for j in range(h)], key=lambda x: (x[0], x[7])))
      for k, v in SK.items()}
WK = {k: dict(v, events=[x[:7] for x in v["events"]]) for k, v in WK.items()}
compare("two pending ratchets tied, entry order against start order, KEYS / PADS / MIDI", SK, WK, 300)

# (l) Step Mode lengths that are not a multiple of 960 (left from tick-mode edits): the player floors them to whole
# steps, so an x2 note of 1500 plays as a one-step x2 note and an x4 note of 2500 as a two-step x4 note. KEYS / PADS /
# MIDI, against the hits written out.
EL = [(0, 1500, 60, 0, 0, 2, 0), (2 * 960, 2500, 62, 0, 0, 4, 0)]
SL = {0: dict(mode=1, count=8, events=EL), 2: dict(mode=2, count=8, events=EL),
      1: dict(mode=0, count=8, events=[(t, n, 0, v, c, v2, 0x100 | (3 + i)) for i, (t, n, p, v, c, v2, ch) in enumerate(EL)])}
WL = {k: dict(v, step=0, events=written_out(v["events"], T16)) for k, v in SL.items()}
compare("Step Mode lengths of 1500 / 2500 (floored to whole steps), KEYS / PADS / MIDI", SL, WL, 200)

# (m) A new ratchet's later hits due in hit 1's own block (Step Mode off, notes of 8 / 16 / 40 / 12 / 6 ticks as x8 /
# x8 / x8 / x4 / x2: 1..5 ticks a hit, a block 12.8 ticks at 300 BPM): they play in that block, not one block late.
# KEYS / PADS / MIDI, against the hits written out.
EQ = [(0, 8, 60, 0, 0, 8, 0), (200, 16, 62, 0, 0, 8, 0), (405, 40, 64, 0, 0, 8, 0), (611, 12, 65, 0, 0, 4, 0), (803, 6, 67, 0, 0, 2, 0)]
SQ = {0: dict(mode=1, step=0, count=4, events=EQ), 2: dict(mode=2, step=0, count=4, events=EQ),
      1: dict(mode=0, step=0, count=4, events=[(t, n, 0, v, c, v2, 0x100 | (3 + i)) for i, (t, n, p, v, c, v2, ch) in enumerate(EQ)])}
WQ = {k: dict(v, events=sorted([(t + (j * n + h // 2) // h, n // h, p, vl, c, 0, ch) for (t, n, p, vl, c, v2, ch) in v["events"]
                                for h in [v2 if v2 in (2, 4, 8) else 1] for j in range(h)], key=lambda x: x[0]))
      for k, v in SQ.items()}
compare("later hits due in hit 1's own block (notes of 6..40 ticks, Step Mode off), KEYS / PADS / MIDI", SQ, WQ, 120)

# ---- 3. saving and loading
nr = {0: dict(mode=1, step=1, events=[(0, 960, 60, 0, 0, 0, 0), (960, 960, 62, 0, 0, 0, 0)]),
      5: dict(mode=0, step=1, events=[(0, 960, 0, 0, 0, 0, 0x101)])}
rig.load(rig.build(nr))
plain = rig.s.save_project()[2]
check(f"a project without ratchets saves the base build's bytes (sha {hashlib.sha256(plain).hexdigest()[:16]})",
      hashlib.sha256(plain).hexdigest()[:16] == BASE_SAVE, hashlib.sha256(plain).hexdigest()[:16])
rt = {0: dict(mode=1, step=1, events=[(0, 960, 60, 0, 0, 4, 0), (960, 960, 62, 0, 0, 0, 0), (1920, 960, 64, 0, 7, 8, 0)]),
      5: dict(mode=0, step=1, events=[(0, 960, 0, 0, 0, 2, 0x101)])}
rig.load(rig.build(rt))
x1 = rig.s.save_project()[2].decode()
notes1 = re.findall(r'<seqevent [^>]*type="note"[^>]*/>', x1)
v2s = [re.search(r'value2="(\d+)"', n).group(1) if "value2" in n else None for n in notes1]
check("saved: value2 on exactly the ratcheted notes, after cond (4, none, 8 / 2)", v2s == ["4", None, "8", "2"], notes1)
rig.load(rig.build({0: dict(mode=1, step=1, events=[(0, 960, 60, 0, 0, 0, 0), (960, 960, 62, 0, 0, 0, 0), (1920, 960, 64, 0, 7, 0, 0)]),
                    5: dict(mode=0, step=1, events=[(0, 960, 0, 0, 0, 0, 0x101)])}))
xp = rig.s.save_project()[2].decode()
check("...and the file is the same project's without ratchets but for those attributes",
      re.sub(r' value2="\d+"(?=/>)', "", x1) == xp and "value2" not in xp)
rig.load(x1)
pool = []
q = rig.seqs[0]
lst = e.r32(q + 0x320 + 0xC) & 0xFFFFFFFF
pl = e.r32(e.r32(q + 0x320 + 0x1C) & 0xFFFFFFFF) & 0xFFFFFFFF
for i in range(e.r32(q + 0x320 + 0x10)):
    h = struct.unpack("<H", rig.uc.mem_read(lst + 2 * i, 2))[0] & 0x3FFF
    pool.append(e.r32(pl + h * 0x18 + 0x14))
x2 = rig.s.save_project()[2].decode()
check(f"loaded again: the engine's notes hold the counts (+0x14: {pool}), and saving again gives the same file",
      pool == [4, 0, 8] and x2 == x1, (pool, x2 == x1))

print(f"\n{fails} failure(s) so far (bank 2 live)")

# ---- 4. without BBEXTRA: the ratchet is the one plain note it was, its count kept
ev = [(0, 960, 60, 0, 0, 4, 0), (2 * 960, 2 * 960, 62, 0, 0, 8, 0)]
nob, A = play({0: dict(mode=1, count=8, events=ev)}, 200, b2live=False)
xa = nob.s.save_project()[2].decode()
_, C = play({0: dict(mode=1, count=8, events=[x[:5] + (0, 0) for x in ev])}, 200, b2live=False)
check(f"without BBEXTRA: a ratcheted note plays as the plain note (audio, notes, messages block for block; {len(ons(A))} note-ons)",
      not same(A, C) and len(ons(A)) == 2, (same(A, C)[:5], len(ons(A))))
check("...and its count is kept on load and save", re.findall(r'value2="(\d+)"', xa) == ["4", "8"], re.findall(r'value2="(\d+)"', xa))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
