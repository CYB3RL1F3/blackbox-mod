"""Long Wavetable notes with samples, through the whole firmware under Unicorn (fwrig.Sim: the audio task's block
FUN_0804caa4 + FUN_0804cb1c, the disk task's loop, the GUI task's frames): what they cost the audio block, and that the
faster render (wt_dsp.c wt_loop: the frame worked out again only when a Sweep leaves it, the fade-in's 96 samples apart,
the phase's fraction in one fixed-point conversion) changed not a bit of the sound.
The project: a savexml'd boot, Wavetable pads with the starting values a pad gets (Poly 4, Detune 12, Attack 800 ms,
Unison 3, Sweep 100 %) at Decay 12 s, 60 s, Hold, Unison 5 / 7 at Detune 50 / 3 / 0 with Sweep down / 0 / up, Oscillator
pads, two Sample pads; loaded by the real loader, its five tables drawn by the GUI task's own frames. Each scenario starts
from that same moment: notes through the engine's pad message, 40 audio blocks (a disk task pass after each, a GUI frame
every 8th); at block 20 every note's clock goes to 97 % of its length (Hold: 25 ms before its 60 s end in Trigger) and
at block 32 to its last samples, so each fades and ends inside the run.
Checked:
  - the sound is CYBERBOX 2.3's, bit for bit: the md5 of Out 1-4 of every block of every scenario hashes to the digest
    the 2.3 build gives (pinned from it);
  - 1 / 2 / 3 Wavetable notes at Decay 12 s with a sample, and the owner's limit (two pads of 4 such notes, 2 samples):
    the audio block's instructions (settled, blocks 5..19) under pinned ceilings below 2.3's (2.3: in DIGEST_BASE_COST);
  - nothing allocates for them: the heap's free room the same before and after, no fault, every note read every block
    until its end.
NOT run: the M7's cycles (Unicorn counts instructions; the tables' SDRAM reads cost more on the unit).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import re

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE

import fwrig

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


DIGEST = "32e12888eeabb748"                                     # CYBERBOX 2.3's sound, every scenario's blocks
BASE_COST = {"1 note": 109_340, "2 notes": 133_646, "3 notes": 157_990, "owner's limit": 292_568}     # 2.3's settled instructions a block
CEIL = {"1 note": 107_300, "2 notes": 128_700, "3 notes": 150_100, "owner's limit": 270_100}   # this build +1 %
START = 'polymode="2" envattack="800" '
PADS = {(0, 0): 'wtwave="1" wtdecay="14" wtdetune="12" ', (0, 1): 'wtwave="2" wtdecay="14" wtdetune="12" ',
        (0, 2): 'wtwave="3" wtdecay="14" wtdetune="12" ', (0, 3): 'wtwave="4" wtdecay="23" wtdetune="12" ',
        (1, 0): 'wtwave="5" wtdecay="24" wtdetune="12" ',
        (1, 1): 'wtwave="1" wtdecay="9" wtdetune="50" wtunison="1" wtsweep="-600" ',
        (1, 2): 'wtwave="2" wtdecay="14" wtdetune="3" wtunison="2" wtsweep="0" wtpos="350" ',
        (1, 3): 'wtwave="3" wtdecay="14" wtdetune="0" wtsweep="400" ',
        (2, 0): 'oscshape="1" wtdecay="14" wtdetune="12" ', (2, 1): 'oscshape="3" oscfm="500" wtdecay="24" '}
SCEN = {"1 note": [(0, 0, 60), (3, 0, 60)],
        "2 notes": [(0, 0, 60), (0, 1, 64), (3, 0, 60)],
        "3 notes": [(0, 0, 60), (0, 1, 64), (0, 2, 67), (3, 0, 60)],
        "owner's limit": [(0, c, n) for c in (0, 1) for n in (48, 55, 60, 64)] + [(3, 0, 60), (3, 1, 67)],
        "60 s and Hold": [(0, 3, 48), (1, 0, 60), (3, 1, 60)],
        "Unison 5 / 7, Detune 50 / 3 / 0, Sweep down / 0 / up": [(1, 1, 36), (1, 2, 84), (1, 3, 100), (1, 1, 60)],
        "Oscillator": [(2, 0, 60), (2, 1, 45), (3, 0, 72)]}
NOTES = {k: sum(1 for r, c, n in v if r < 3) for k, v in SCEN.items()}

s = fwrig.Sim(fwrig.IMAGE, True, {f"s{k}.wav": fwrig.wav16(48000 * 3, seed=k + 1) for k in range(2)})
e, uc = s.e, s.uc
ran, one, x = s.save_project()
x = x.decode()
for (r, c), a in PADS.items():
    m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ', x)
    x = x.replace(m.group(0), m.group(0) + a)
    for k, v in (("polymode", "2"), ("envattack", "800")):
        x = re.sub(rf'(<cell row="{r}" column="{c}" layer="0"[^\n]*\n *<params [^\n]*?){k}="0"', rf'\1{k}="{v}"', x)
for c in range(2):
    m = re.search(rf'<cell row="3" column="{c}" layer="0" filename="" type="samtempl">', x)
    x = x.replace(m.group(0), f'<cell row="3" column="{c}" layer="0" filename="\\\\Kit\\\\s{c}.wav" type="sample">')
s.settle(5)
loaded = s.request_load(x.encode())
J3 = s.call(e.sym["j3_block"])[1]
AREA = J3 + 0x40
for k in range(600):
    assert s.step(gui=True), s.b.crashes
    d = bytes(uc.mem_read(AREA, 0x18))
    if k > 300 and sorted(t for t, f in zip(d[8:16], d[16:24]) if f == 8 and t < 20) == [0, 1, 2, 3, 4]:
        break
check(f"the project (Wavetable pads at the starting values, Decay 12 s / 60 s / Hold, Oscillator pads, two samples) loads "
      f"and the GUI's frames draw its five tables ({k} steps)",
      ran and one and loaded == (True, 1) and k < 599, (ran, one, loaded, k))
SLOTS = AREA + 0xF0
SNAP = [(a, bytes(uc.mem_read(a, z - a + 1))) for a, z, _ in uc.mem_regions() if not 0x08000000 <= a < 0x08200000]
CTX = {k: dict(v) for k, v in s.tasks.items()}
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
nc, cnt = {}, {"n": 0, "reads": 0, "card": 0}


def onb(u, a, sz, _):
    if s.b.stage == "audio":
        k = nc.get((a, sz))
        if k is None:
            k = nc[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
        cnt["n"] += k


uc.hook_add(UC_HOOK_BLOCK, onb)
uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: cnt.__setitem__("reads", cnt["reads"] + 1),
            begin=e.sym["wt_voice_read"] & ~1, end=e.sym["wt_voice_read"] & ~1)
card_read = s.card.f_read


def f_read():
    cnt["card"] += 1
    card_read()


s.e.stubs[fwrig.F_READ] = f_read
uc.ctl_flush_tb()                                    # the counting hook in every block translated before it


def ff(frac):
    """every Wavetable / Oscillator note's clock to frac of its length (Hold: 20 ms before its 60 s end)"""
    for k in range(32):
        a = SLOTS + 0x40 * k
        m, at = e.r32(a) & 0xFFFFFFFF, None
        if m == 0x56545733:
            at = a + 28                              # struct wt_voice t, dur (wt.h)
        elif m == 0x4F435333:
            at = a + 40                              # struct osc_voice t, dur (osc.h)
        if at:
            dur = e.r32(at + 4) & 0xFFFFFFFF
            if dur != 0xFFFFFFFF:
                e.w32(at, int(dur * frac))
            elif frac < 0.99:                        # (once: Hold then ends on its own clock)
                e.w32(at, 60 * 48000 - 1200)


def free():
    return (e.r32(fwrig.TOP) - e.r32(fwrig.LOW)) & 0xFFFFFFFF


res, md5s = {}, []
for name, notes in SCEN.items():
    for a, data in SNAP:
        uc.mem_write(a, data)
    s.tasks = {k: dict(v) for k, v in CTX.items()}
    for r, c, n in notes:
        s.pad_msg(0x42, r, c, n, 100)
    ins, reads, ok, f0 = [], [], True, free()
    cnt["card"] = 0
    for b in range(40):
        if b in (20, 32):
            ff(0.97 if b == 20 else 0.9999)
        cnt["n"] = cnt["reads"] = 0
        ok = ok and s.audio_block() and s.disk_step() and (b % 8 != 0 or s.gui_frame())
        if not ok:
            break
        md5s.append(hashlib.md5(s.out()).hexdigest())
        ins.append(cnt["n"])
        reads.append(cnt["reads"])
    res[name] = dict(ok=ok, ins=sum(ins[5:20]) // 15, reads=reads, card=cnt["card"], free=(f0, free()))
    print(f"     {name}: {res[name]['ins']:,} instructions a block (settled), notes read a block {reads[:3]}..{reads[18:21]}"
          f"..{reads[-3:]}", flush=True)

digest = hashlib.sha256("".join(md5s).encode()).hexdigest()[:16]
check(f"the sound is CYBERBOX 2.3's, bit for bit: Out 1-4 of all {len(md5s)} blocks of the {len(SCEN)} scenarios hash to "
      f"2.3's digest ({digest})", digest == DIGEST and len(md5s) == 40 * len(SCEN), (digest, len(md5s)))
check("no scenario faults; every note of ours is read in every block until its end (block 32 on), then none; the heap's "
      "free room the same before and after (nothing streams or allocates for them)",
      all(r["ok"] and r["reads"][:20] == [NOTES[k]] * 20 and r["reads"][-1] == 0
          and r["free"][0] == r["free"][1] for k, r in res.items()),
      {k: (r["ok"], r["reads"][:2], r["reads"][-2:], r["card"], r["free"]) for k, r in res.items()})
for k in BASE_COST:
    check(f"{k} at Decay 12 s with samples: {res[k]['ins']:,} instructions a block (at most {CEIL[k]:,}; 2.3: "
          f"{BASE_COST[k]:,})", res[k]["ins"] <= CEIL[k], (res[k]["ins"], CEIL[k]))
print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
