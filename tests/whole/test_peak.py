"""The audio task's peak blocks (the 12-22 profile), on the patched image under Unicorn, the profile's own mix: Wavetable
pads (Poly 4, Attack 800 ms, Detune 12), two long samples and two short ones, every pad sending to Delay and Reverb, its
Filter at -250 / Res 600, LFO 2 on the cutoff and LFO 3 on Res.
 1 The reverb's pre-delay line is cleared where it is built (its constructor, patches/fx2.py since 2.5: in main at
   boot, before the reverb is linked in), so the first block that sends to the reverb no longer clears it (~200,000).
 2 fx2.c clear(): 8 floats a pass, two at a store.  3 A Wavetable note's seven settings in one walk (wt_voice.c).
 4 The filter's switching block: its weight once a sample for both channels, the dry signal a block copy.
 5 A Wavetable note's 96-sample fade-in in the fixed / same-level loops (wt_dsp.c).
 Fixes 1-5 change no sample: every block's output is pinned to the base image's (CYBERBOX 2.4 + the monitor).
 6 The CPU guard charges each Oscillator / Wavetable voice's filter while it runs (wt_voice.c FILT_COST), so with many
   voices the newest notes go lite before the block overruns; without a filter nothing changes. Its exact charges are
   pinned from the guard's own sums (Wavetable: the 12-note first block; Oscillator: 16 Noise notes, a cost that does
   not depend on pitch or on lite)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import re
import struct
import time

import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R4, UC_ARM_REG_R6

fails = 0
T0 = time.time()


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


# the base image's outputs (sha256 of each block's 0x1000 output bytes, first 16 hex digits, joined, sha256'd again)
BASE_P3 = "9c4949947c225f92"        # 3 Wavetable notes + 4 samples, 48 blocks
BASE_M3N4 = "aa342cbcf4936c9d"      # 12 Wavetable notes + 4 samples, no filter / LFOs, notes again at block 40, 48 blocks

EV = []
B = {}
_boot = fwrig.Boot.boot


def hboot(u, a, sz, _):
    st = B["b"].stage
    if a == 0x08063468:
        EV.append(("ctor", st, u.reg_read(UC_ARM_REG_R4) + 0x78))
    elif a == 0x0806346C:
        d = u.reg_read(UC_ARM_REG_R4) + 0x78
        EV.append(("built", st, d, bytes(u.mem_read(d + 0x10, 2))))
    elif a == 0x08052646:
        EV.append(("linked", st, u.reg_read(UC_ARM_REG_R6) + 0x78))


def boot(self):
    B["b"] = self
    for a in (0x08063468, 0x0806346C, 0x08052646):
        self.uc.hook_add(UC_HOOK_CODE, hboot, begin=a, end=a)
    return _boot(self)


fwrig.Boot.boot = boot
MODS = ('<modsource dest="dualfilcutoff" src="lfo2" slot="0" amount="600"/>',
        '<modsource dest="res" src="lfo3" slot="1" amount="400"/>')


def scenario(nwt, npn, mix, refire, nb, watch=(), osc=0, npads=3, lfo=1):
    """The profile's project (peak.py), its notes at block 0 (and again, 12 up, at `refire`): per block (instructions,
    digest, the fills of 0x0805f614 in the audio task, instructions inside fx2_core), and the slots at `watch` blocks."""
    files = {f"s{k}.wav": fwrig.wav16(48000 * 60, seed=k + 1) for k in range(2)}
    files.update({f"h{k}.wav": fwrig.wav16(24000, seed=10 + k) for k in range(2)})
    s = fwrig.Sim(fwrig.IMAGE, True, files)
    assert s.ok
    e, uc = s.e, s.uc
    x = s.save_project()[2].decode()

    def pad(r, c, fname=None, kind="samtempl", extra="", sets=()):
        nonlocal x
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        prm = m.group(2)
        for k, v in sets:
            prm = re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
        if mix:
            for k, v in (("fx1send", 600), ("fx2send", 500), ("dualfilcutoff", -250), ("res", 600), ("lfo2rate", 7),
                         ("lfo3rate", 9)):
                prm = re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
        mods = "".join(f"{m.group(1)}{l}\n" for l in MODS) if mix and lfo else ""
        fn = f"\\\\Kit\\\\{fname}" if fname else ""
        x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="{fn}" type="{kind}">\n'
                                  f'{m.group(1)}<params {extra}{prm}/>\n{mods}')
    wtc = (0, 1, 2)[:nwt] + (3,)
    for c in wtc:
        pad(0, c, extra=f'oscshape="{osc}" oscsub="0" wtdecay="24" ' if osc else f'wtwave="{c + 1}" wtdecay="24" wtdetune="12" ',
            sets=(("polymode", 2), ("envattack", 800)))
    for c in range(2):
        pad(1, c, f"s{c}.wav", "sample", sets=(("cellmode", 0),))
    nsh = 2 if mix else 0
    for c in range(nsh):
        pad(3, c, f"h{c}.wav", "sample")
    s.settle(5)
    assert s.request_load(x.encode())[0]
    j3 = s.call(e.sym["j3_block"])[1]
    area = j3 + 0x40

    def cache():
        d = bytes(uc.mem_read(area, 0x40))
        return list(struct.unpack_from("<8b", d, 8)), list(d[16:24])
    n = 0
    while True:
        assert s.step(gui=True), s.b.crashes
        n += 1
        tb, fr = cache()
        if n > 60 and (osc or all(any(tb[i] == c and fr[i] == 8 for i in range(8)) for c in wtc) or n > 400):
            break
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
    info = {}
    fx_lo = e.sym["fx2_core"] & ~1
    fx_hi = min(v & ~1 for v in e.sym.values() if (v & ~1) > fx_lo)   # the next symbol: fx2_core alone
    cnt = [0, 0]
    fills = []

    def onb(u, a, sz, _):
        if s.b.stage != "audio":
            return
        k = info.get((a, sz))
        if k is None:
            k = info[(a, sz)] = len(list(md.disasm_lite(bytes(uc.mem_read(a, sz)), a))) or 1
        cnt[0] += k
        if fx_lo <= a < fx_hi:
            cnt[1] += k

    def onf(u, a, sz, _):
        if s.b.stage == "audio":
            fills.append((u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1)))
    uc.hook_add(UC_HOOK_BLOCK, onb)
    uc.hook_add(UC_HOOK_CODE, onf, begin=0x0805F614, end=0x0805F614)
    uc.ctl_flush_tb()

    def fire(off=0):
        for c in range(min(nwt, npads)):
            for j in range(npn):
                s.pad_msg(0x42, 0, c, 48 + 7 * c + (0, 4, 7, 11)[j] + off, 100)
        for c in range(2):
            s.pad_msg(0x42, 1, c, 60 + off, 100)
        for c in range(nsh):
            s.pad_msg(0x42, 3, c, 60 + off, 100)
    fire()
    res, slots = [], {}
    for b in range(nb):
        if b == refire:
            fire(12)
        cnt[0] = cnt[1] = 0
        fills.clear()
        assert s.audio_block(), s.b.crashes
        res.append((cnt[0], hashlib.sha256(s.out()).hexdigest()[:16], list(fills), cnt[1]))
        if b in watch:
            rows = []
            for i in range(32):
                d = bytes(uc.mem_read(area + 0xF0 + 0x40 * i, 0x40))
                if struct.unpack_from("<I", d)[0] in (0x56545733, 0x4F435333):   # a Wavetable / an Oscillator note
                    rows.append((i, d[13], struct.unpack_from("<I", d, 28)[0], d[3]))   # slot, lite, t (Wavetable), kind
            slots[b] = rows
            slots[b, "guard"] = struct.unpack("<6i", bytes(uc.mem_read(area + 0xD4 + 4, 24)))   # used, full, prev, over, wt, wprev
        assert s.disk_step()
        if b % 4 == 0:
            assert s.gui_frame()
    return res, slots


def joined(res, k=None):
    return hashlib.sha256("".join(r[1] for r in res[:k]).encode()).hexdigest()[:16]


# --- 1: where the pre-delay line is built and cleared
a = scenario(3, 1, 1, None, 48)
print(f"  (scenario: 3 notes, {time.time() - T0:.0f}s)")
ctor = [v for v in EV if v[0] == "ctor"]
built = [v for v in EV if v[0] == "built"]
linked = [v for v in EV if v[0] == "linked"]
check("the reverb's pre-delay line is built once, in main at boot (before any task runs)",
      len(ctor) == 1 and ctor[0][1] == "main", ctor)
check("... and the reverb is linked into the engine's list only after its constructor has returned",
      len(linked) == 1 and EV.index(linked[0]) > EV.index(built[0]) and linked[0][2] == ctor[0][2], EV)
check("... where its line is cleared at once: the mark (+0x10) is gone when the constructor returns (stock: 1, cleared "
      "by the first block that sends to it)", built and built[0][3] == b"\x00\x00", built)
big = [f for r in a[0] for f in r[2] if f[1] >= 0x10000]
check("no audio block fills the 256 KB line (stock: the first block after a load that sends to the reverb, ~200,000 "
      "instructions)", not big, big)
check(f"the first block after a load: {a[0][0][0]:,} instructions (base 837,257), at most 480,000", a[0][0][0] <= 480_000)
check(f"2: fx2_core's own share of it (the plate's buffers cleared): {a[0][0][3]:,} instructions (base ~214,500), at "
      "most 60,000", a[0][0][3] <= 60_000)
check("1-6 change no sample of it: 48 blocks, each the base image's", joined(a[0]) == BASE_P3, joined(a[0]))

# --- 3, 4, 5 and 6: 12 notes, then 12 more over them (the 24-voice block)
r = scenario(3, 4, 1, 40, 42, watch=(0, 40, 41))
print(f"  (scenario: 12 notes, {time.time() - T0:.0f}s)")
check(f"3-5: the 12-note first block: {r[0][0][0]:,} instructions (base 1,302,788), at most 850,000",
      r[0][0][0] <= 850_000)
check(f"... 12 notes starting over 12 sounding (block 40): {r[0][40][0]:,} (base 1,131,042), at most 1,030,000",
      r[0][40][0] <= 1_030_000)
new = [v for v in r[1][40] if v[2] == 128]
check("6: with the filters charged, all 12 notes begun over 12 sounding go lite (base: the first of them full)",
      len(new) == 12 and all(v[1] for v in new), r[1][40])
check(f"... the 24-voice block after it: {r[0][41][0]:,} instructions (base 1,072,476), at most 1,045,000",
      r[0][41][0] <= 1_045_000)
check("... and 3 of the first 12 (the newest) lite from their start: 12 x (190 + 40 + 110) x 128 is over OSC_CEIL",
      sum(v[1] for v in r[1][40] if v[2] > 128) == 3, r[1][40])
check("... the guard charged their first block with their filters: 9 full x (190 + 40 + 110) x 128 + 3 lite x (105 + 40 + "
      "110) x 128 = 489,600 for the Wavetable notes", r[1][0, "guard"][4] == 9 * 340 * 128 + 3 * 255 * 128 and
      sum(v[1] for v in r[1][0]) == 3, (r[1][0, "guard"], r[1][0]))

# --- 6 on Oscillator notes: 16 Noise notes (each 70 + 40 + 110 a sample with its filter: 12 fit OSC_BUDGET, 16 x 110 without)
o = scenario(4, 4, 1, None, 2, watch=(0,), osc=5, npads=4, lfo=0)
print(f"  (scenario: 16 Oscillator notes, {time.time() - T0:.0f}s)")
og, orow = o[1][0, "guard"], o[1][0]
check("6: Oscillator notes are charged their filters too: of 16 new Noise notes the first 12 play full (12 x 220 x 128 "
      "fits OSC_BUDGET, 13 does not), the newest 4 lite", len(orow) == 16 and all(v[3] == 0x4F for v in orow)
      and sorted(v[1] for v in orow) == [0] * 12 + [1] * 4 and og[1] == 12 * 220 * 128, (og, orow))
check("... and the lite ones with theirs: the block's charge 16 x 220 x 128", og[0] == 16 * 220 * 128, og)

# --- 6 without a filter: the guard as before, every sample as before
m = scenario(3, 4, 0, 40, 48, watch=(40,))
print(f"  (scenario: 12 notes, no filter, {time.time() - T0:.0f}s)")
newm = [v for v in m[1][40] if v[2] == 128]
check("without a filter nothing is charged for it: the notes begun over 12 sounding as before (one full, 11 lite)",
      len(newm) == 12 and sum(v[1] for v in newm) == 11, m[1][40])
check(f"... and 1-6 change no sample: 48 blocks, each the base image's (its first block {m[0][0][0]:,}, base 488,365)",
      joined(m[0]) == BASE_M3N4, joined(m[0]))

print(f"\n{fails} failure(s) [{time.time() - T0:.0f}s]")
sys.exit(1 if fails else 0)
