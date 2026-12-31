"""The LIVE BENCHMARK scene (2.6): everything the owner plays live at once, whole firmware, as the yardstick for every
CPU, memory-placement and screen optimisation. Every optimisation is bit-identical: the bar's audio and every screen it
presents here must stay byte for byte what the proven tree gives (BASE), and no audio block, GUI frame, page change or
live edit may cost more instructions than BASE (+ ACCEPTED: the grey needles of screen 0x18, 2.7). An optimisation that
lowers a figure lowers BASE with it (tightening is allowed; raising BASE never: a cost the owner accepts goes in ACCEPTED
with its reason).

Whole firmware (fwrig.Sim): a real boot, bank 2 live, the real project loader, the audio / disk / GUI tasks; FZ+DN set
as the unit's reset handler does (0x080403e4). Run from a built tree's root, on the dev build (what check.sh builds).
THE SCENE (128 BPM, 16 sequences playing): 2 Wavetable pads (Unison 5, Poly) and an Oscillator pad playing 4-note
chords, a Granular pad, a Slicer with slice Directions (Reversed / Glitch / Random) and a ChopShop (Stretch Cyclic) on
a drum loop, a Clip stretched 120 -> 128 BPM (Keyframe), a 60 s streamed stem, 8 drum hits played by a PADS sequence
with ratchets x2 / x4 / x8 and an EUCLID sequence, filters with drive and LFO2 crossing the centre, a LIVE REC take on a
cutoff, 7 MOD sequences, a MIDI CC swept into a resonance, FX1 delay (Motion), FX2 Room, FX3 crusher, FX4 flanger,
Prism, the Smash compressor and the Clipper.
PHASE A (720 blocks: the sequences start on the transport's bar line 14 blocks in, then one whole bar; the pad grid
on screen): audio instructions per block (mean, p99, max), the GUI's per
frame (the DMA2D poll excluded), the audio digest and the presented frames' digest, stream health, every feature's
entry reached.
PAGES and EDITS, while STOPPED and while PLAYING, each from the same state in forked children: a tour of 10 page
changes (the switch and 8 frames each); 7 live edits (Filter knob, a ratchet, a EUCLID ring, a slice Direction, a WT
Position, a WT table, the delay's Type) against a control without the edit: applied, on screen at the next frame,
nothing cut (no stop broadcast, the same note-ons, RMS kept), their instructions and presented frames.
Their ':px' pins are what the display shows (the glass, as test_g4roll.py takes it): at each FUN_0808f7e8(surface,
layer), the surface's bytes and the DMA2D's foreground CLUT (0x52001400, 1 KB) are hashed for that LTDC layer; the
LTDC shows, per layer, the last one presented. Every frame records both layers' glass and, in order, each present that
changed a layer's glass (a present of the same picture with the same CLUT shows nothing new and is not counted).
NOT seen: cycles (instruction counts only: a memory-placement change such as ITCM / DTCM shows here as bit-identity
and no instruction increase; its gain is measured by the cycle model), caches, SDRAM latency, DMA2D timing, SD latency
(reads are instant), interrupts.
env: LB_PIN=1 prints this run's pins (for a new BASE after an approved change) instead of checking.
The ':px' pins were taken again (LB_PIN=1) on the same BASE tree when they became the glass (26 Dec 2026); every
other pin is unchanged.
2.7 (owner, 27 Dec 2026): two sets of pins were taken again, once, everything else is 2.6's.
 - audio_sha (2.6: d1fdb79a0c88db16): the bar sweeps CC 74 into pad (0,0)'s Resonance and a CC on a pad's knob now moves
   the knob over its whole range. With src/midi/ccabs.c's cca_frame held off the same tree gives 2.6's hash, both bars.
 - the ':px' of pad (0,0)'s Main page (page1, page6 and the Filter edit, stopped and playing): the grey needles, and Res'
   needle and number show the knob itself, in white (2.6: the knob + the CC, in cyan). With the needles and cca_frame
   off the six are 2.6's. (The scene gives that CC slot 3, one past stock's 0..2, which no unit writes: stock's page then
   puts the slot's source, 0x804a, over the Res knob's value, so it reads 3284.2 %; 2.6 drew its clamped sum, 100 %.)
2.9 (29 Dec 2026): 25 ':px' pins were taken again, once; nothing else. Every picture of the tour and of the edits, 2.8's against
2.9's, pixel for pixel and CLUT for CLUT, differs in two places at most: the pad pages' tab bar (the owner's one LFO button and
Main+: rows 202..239), and, while stopped, the last digit of the status bar's R figure (28 % for 27 %: the new settings' 4 KB).
2.11 (30 Dec 2026): 6 ':px' pins were taken again, once; nothing else. The same pictures, 2.10's against 2.11's, differ in two places alone: the
word FILE in the delay page's header (the owner's button: 216 px, rows 31..44, columns 61..106) and the "..." box of the Slicer's Direction
row when it is the row selected (the owner's Reverse to modulate: 288 px, rows 173..198, columns 304..315).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import collections
import hashlib
import json
import math
import os
import pickle
import re
import shutil
import struct
import subprocess
import time

if not shutil.which("arm-none-eabi-nm"):
    os.environ["PATH"] = os.path.expanduser("~/.local/arm-gnu-toolchain-15.2.rel1-darwin-arm64-arm-none-eabi/bin") + ":" + os.environ["PATH"]
import numpy as np
import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from unicorn.arm_const import UC_ARM_REG_SP

CYCDIR = os.environ.get("CYCDIR", "")             # the cycle model (research tool, not in the repo): CYC=1 only
OUT = os.environ.get("OUT", "")
ENV = lambda k, d: os.environ.get(k, d)  # noqa: E731
NB, WARM, GE = int(ENV("NB", "720")), int(ENV("WARM", "1500")), int(ENV("GE", "4"))
DLY, STR, CYC, CAL = ENV("DLY", "motion"), int(ENV("STR", "2")), ENV("CYC", "0") == "1", ENV("CAL", "mem")
EDITS, FR, CCEVERY, TOPK = ENV("EDITS", "1") == "1", int(ENV("FR", "8")), int(ENV("CCEVERY", "6")), int(ENV("TOPK", "10"))
BPM, SR = 128, 48000
t0 = time.time()


def log(*a):
    print(f"[{time.time() - t0:5.0f}s]", *a, flush=True)


# ---- FZ + DN, as the unit's reset handler (0x080403e4 / 0x080403fe)
_boot = fwrig.Boot.boot


def _bz(self):
    self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x03000000)
    return _boot(self)


fwrig.Boot.boot = _bz


# ---- the files (deterministic)
def wav(l, r):
    pcm = (np.clip(np.stack([l, r], 1), -1, 1) * 32000).astype("<i2").tobytes()
    fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 2, SR, SR * 4, 4, 16)
    body = b"WAVE" + fmt + struct.pack("<4sI", b"data", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(body)) + body


def drums(bars, bpm, seed):
    s16 = SR * 60 / bpm / 4
    n = int(round(16 * bars * s16))
    l, r = np.zeros(n), np.zeros(n)
    rng = np.random.default_rng(seed)
    t = np.arange(int(0.4 * SR)) / SR
    kick = np.sin(2 * np.pi * (50 * t + 130 * (1 - np.exp(-t * 30)) / 30)) * np.exp(-t * 9) * 0.9
    sn = (rng.standard_normal(len(t)) * 0.6 + 0.5 * np.sin(2 * np.pi * 190 * t)) * np.exp(-t * 22)
    hat = np.diff(rng.standard_normal(int(0.05 * SR) + 1)) * np.exp(-np.arange(int(0.05 * SR)) / SR * 90) * 0.35

    def put(at, sig, pan=0.0):
        a = int(at)
        m = min(len(sig), n - a)
        if m > 0:
            l[a:a + m] += sig[:m] * (1 - pan)
            r[a:a + m] += sig[:m] * (1 + pan)
    for k in range(16 * bars):
        p = k % 16
        if p in (0, 6, 10):
            put(k * s16, kick)
        if p in (4, 12):
            put(k * s16, sn)
        if p % 2 == 0:
            put(k * s16, hat, -0.3)
        if p % 4 == 3:
            put(k * s16, hat * 0.6, 0.3)
    return wav(l * 0.7, r * 0.7), s16


def hit(kind, seed):
    rng = np.random.default_rng(seed)
    t = np.arange(int(0.3 * SR)) / SR
    if kind == "kick":
        x = np.sin(2 * np.pi * (45 * t + 120 * (1 - np.exp(-t * 35)) / 35)) * np.exp(-t * 10)
    elif kind == "snare":
        x = (rng.standard_normal(len(t)) * 0.6 + 0.4 * np.sin(2 * np.pi * 200 * t)) * np.exp(-t * 25)
    elif kind == "hat":
        x = np.diff(rng.standard_normal(len(t) + 1)) * np.exp(-t * 80) * 0.5
    else:
        x = np.sin(2 * np.pi * (300 + 200 * rng.random()) * t) * np.exp(-t * 18) * 0.6
    return wav(x * 0.8, x * 0.8)


LOOP, S16 = drums(4, BPM, 7)
CHOP, _ = drums(4, BPM, 9)
HITS = ["kick", "snare", "hat", "perc", "kick", "snare", "hat", "perc"]
FILES = {"loop.wav": LOOP, "chop.wav": CHOP, "clip.wav": fwrig.wav16(SR * 30, seed=21), "stem.wav": fwrig.wav16(SR * 60, seed=22),
         "gran.wav": fwrig.wav16(SR * 4, seed=23)}
FILES.update({f"h{k}.wav": hit(HITS[k], 30 + k) for k in range(8)})

s = fwrig.Sim(fwrig.IMAGE, True, FILES)
assert s.ok, s.b.crashes
e, uc = s.e, s.uc
APP, SET = fwrig.APP, fwrig.APP + 0x8C90
ENG, GUI_PTR, TAG_REF, TAG_MSG = 0x24037038, 0x24002E6C, 0x080EAF38, 0x080CFBA4
MIDI_MGR = 0x24002E88

# ---- DMA2D at register level and the tick (the provers' frames3.py / test_guicost.py): fills done at once, the poll's
# own spin not counted
DMA2D = 0x52001000
try:
    uc.mem_map(DMA2D & ~0xFFF, 0x1000)
except Exception:
    pass


def d_cr(u, acc, a, sz, v, _):
    cr = struct.unpack("<I", u.mem_read(DMA2D, 4))[0]
    if cr & 1:
        u.mem_write(DMA2D, struct.pack("<I", cr & ~1))


def d_w(u, acc, a, sz, v, _):
    if a != DMA2D or not v & 1:
        return
    r = lambda o: struct.unpack("<I", u.mem_read(DMA2D + o, 4))[0]  # noqa: E731
    if (v >> 16) & 7 == 3:
        nlr, omar, oor, opf, col = r(0x44), r(0x3C), r(0x40) & 0xFFFF, r(0x34) & 7, r(0x38)
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(opf, 1)
        for y in range(nl):
            u.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
    u.mem_write(DMA2D + 4, struct.pack("<I", 2))


uc.hook_add(UC_HOOK_MEM_WRITE, d_w, begin=DMA2D, end=DMA2D + 0xFFF)
uc.hook_add(UC_HOOK_MEM_READ, d_cr, begin=DMA2D, end=DMA2D + 3)
CLK = {"t": 0, "spin": 0}


def tick():
    lr = uc.reg_read(UC_ARM_REG_LR) & ~1
    if 0x0807ABC2 <= lr < 0x0807AC38:
        CLK["spin"] += 1
        e.ret(CLK["t"] + CLK["spin"])
        return
    CLK["t"] += 1
    CLK["spin"] = 0
    e.ret(CLK["t"])


e.stubs[fwrig.HAL_GETTICK] = tick
uc.ctl_flush_tb()
s.settle(5)
if "gord_frame" in e.sym or "gord_change" in e.sym:
    s.call(0x08093ECC, fwrig.APP + 0x8C90, 0x196, 0, on="gui")   # 2.8's Clips Order: Bottom to top, the screens BASE has
x = s.save_project()[2].decode()
x = re.sub(r'globtempo="\d+"', f'globtempo="{BPM}"', x)


# ---- the project
def pad(r, c, fname, kind, sets=(), mods=(), extra="", slices=None):
    global x
    m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n( *)<slices/>', x)
    prm = m.group(2)
    for k, v in sets:
        prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
        assert n == 1, k
    ind = m.group(1)
    ms = "".join(f'{ind}{md}\n' if isinstance(md, str) else f'{ind}<modsource dest="{md[0]}" src="{md[1]}" slot="{md[2]}" amount="{md[3]}"/>\n'
                 for md in mods)
    sl = "<slices/>" if not slices else "<slices>" + "".join(f'<slice pos="{p}"/>' for p in slices) + "</slices>"
    fn = f"\\\\Kit\\\\{fname}" if fname else ""
    x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="{fn}" type="{kind}">\n{ind}<params {extra}{prm}/>\n{ms}{m.group(3)}{sl}')


def seqsrc(n):
    return f"seq{n}g0"


# LIVE REC take (liverec.h / test_liverec_xml.py's reference encoder): 1 loop, bar clock, one bar, 32 events
def varint(v):
    out = b""
    while v >= 0x80:
        out += bytes([v & 0x7F | 0x80])
        v >>= 7
    return out + bytes([v])


def zz(d):
    d = (d + 0x80000000) % 0x100000000 - 0x80000000
    return ((d << 1) ^ (d >> 31)) & 0xFFFFFFFF


def lrec_src(evs, loops=1, bind=16, ln=3840, start=0):
    import base64
    b = bytes([0x10 | loops, bind]) + varint(ln) + varint(start) + varint(len(evs))
    pp = pb = 0
    for pos, val in evs:
        bits = struct.unpack("<I", struct.pack("<f", val))[0]
        b += varint(pos - pp) + varint(zz(bits - pb))
        pp, pb = pos, bits
    b += struct.pack("<H", sum(b) & 0xFFFF)
    t = base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    return "lv" + "'".join(t[k:k + 448] for k in range(0, len(t), 448))


TAKE = lrec_src([(k * 120, round(-0.6 + 1.2 * (k if k <= 16 else 32 - k) / 16, 4)) for k in range(32)])   # a triangle
SL_LOOP = [int(round(k * 2 * S16)) for k in range(32)]
# slice Directions (slicedir.h): word 0 = slices 0..15 (0-based), 2 bits each: 1 Reversed, 2 Glitch, 3 Random
DIRS = {1: 1, 5: 1, 9: 1, 3: 2, 11: 2, 7: 3, 15: 3}
W0 = sum(v << (2 * k) for k, v in DIRS.items())
W0 = W0 - (1 << 32) if W0 >= 1 << 31 else W0

pad(0, 0, None, "samtempl", (("polymode", 2), ("envattack", 200), ("dualfilcutoff", -300), ("res", 600), ("overdrive", 300),
                             ("fx1send", 400), ("fx2send", 500), ("lfo2rate", 7), ("lfo3rate", 9)),
    (("dualfilcutoff", "lfo2", 0, 600), ("res", "lfo3", 1, 300),
     '<modsource dest="res" src="midicc" mchan="0" ccnum="74" slot="3" amount="800"/>', ("fx3send", seqsrc(14), 2, 400)),
    extra='wtwave="2" wtunison="1" wtsweep="400" wtdetune="20" wtdecay="24" ')
pad(0, 1, None, "samtempl", (("polymode", 2), ("envattack", 100), ("dualfilcutoff", -200), ("res", 500), ("fx1send", 300),
                             ("fx2send", 400)),
    ((("dualfilcutoff", TAKE, 2, 1000)),), extra='wtwave="5" wtunison="1" wtsweep="-300" wtdetune="30" wtdecay="24" ')
pad(0, 2, None, "samtempl", (("polymode", 2), ("dualfilcutoff", 200), ("res", 400), ("fx1send", 200), ("fx2send", 300), ("lfo2rate", 6)),
    (("dualfilcutoff", "lfo2", 0, 500), ("res", seqsrc(16), 1, 400)), extra='oscshape="3" oscfm="300" ')
pad(0, 3, "gran.wav", "sample", (("cellmode", 3), ("polymode", 2), ("dualfilcutoff", -100), ("fx1send", 200), ("fx2send", 600)),
    (("dualfilcutoff", seqsrc(15), 0, 500),))
pad(1, 0, "loop.wav", "sample", (("cellmode", 2), ("dualfilcutoff", -300), ("res", 500), ("overdrive", 400), ("fx1send", 400),
                                 ("fx2send", 500), ("lfo2rate", 7)),
    (("dualfilcutoff", "lfo2", 0, 600), ("dualfilcutoff", seqsrc(10), 1, 400)), slices=SL_LOOP,
    extra=f'slicersync="1" slicedir0="{W0}" ')
pad(1, 1, "chop.wav", "sample", (("cellmode", 2), ("chopshop", 1), ("stretch", 3), ("samtrigtype", 1), ("dualfilcutoff", -250),
                                 ("res", 450), ("fx1send", 300), ("fx2send", 300)),
    (("dualfilcutoff", seqsrc(11), 0, 400),), slices=SL_LOOP, extra='slicersync="1" ')
pad(1, 2, "clip.wav", "sample", (("cellmode", 1), ("stretch", STR), ("beatcount", 60), ("fx1send", 150), ("fx2send", 250)))
pad(1, 3, "stem.wav", "sample", (("fx2send", 200),))
for k in range(8):
    pad(2 + k // 4, k % 4, f"h{k}.wav", "sample", (("fx1send", 100 + 25 * k), ("fx2send", 150 + 20 * k), ("dualfilcutoff", -50 * (k % 3)),
                                                   ("polymode", 2)))


def fxcell(kind, sets, mods=()):
    global x
    m = re.search(rf'(<cell row="\d" layer="3" type="{kind}">\n( *)<params )([^\n]*)/>\n', x)
    prm = m.group(3)
    for k, v in sets:
        prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
        if n == 0:
            prm = f'{k}="{v}" ' + prm
    x = x.replace(m.group(0), m.group(1) + prm + "/>\n" + "".join(
        f'{m.group(2)}<modsource dest="{d}" src="{sr}" slot="{sl}" amount="{a}"/>\n' for d, sr, sl, a in mods))


fxcell("delay", (("fx1algo", {"motion": 2, "munchi": 1}[DLY]), ("motionkind", 1), ("feedback", 450)), (("delaymustime", seqsrc(12), 0, 500),))
fxcell("reverb", (("fx2algo", 1), ("decay", 650)), (("decay", seqsrc(13), 0, 400),))
# FX3 / FX4 rows (test_fx34.py's with_fx): knobs and per-pad sends fx34s<pad + 1>
S3 = {1: 300, 5: 300, 6: 250, 9: 200, 11: 250}
S4 = {1: 200, 2: 300, 6: 400, 10: 200, 12: 300}
x = x.replace('<cell row="3" layer="3" type="null">\n            <params/>',
              '<cell row="3" layer="3" type="null">\n            <params fx3bits="8" fx3crush="500" fx3drive="300" '
              + " ".join(f'fx34s{q}="{v}"' for q, v in S3.items()) + "/>")
x = x.replace('<cell row="4" layer="3" type="null">\n            <params/>',
              '<cell row="4" layer="3" type="null">\n            <params fx4depth="600" fx4feedback="500" '
              + " ".join(f'fx34s{q}="{v}"' for q, v in S4.items()) + "/>")
assert 'fx3bits="8"' in x and 'fx4depth="600"' in x

# ---- sequences
NOTE = '<seqevent step="{s}"{ch} type="note" strtks="{t}" pitch="{p}" lencount="{lc}" lentks="{n}"{v2}/>'


def seq(n, disp, steps, events, dest=0, extra=""):
    """events: (tick, pitch, length, chan or None, value2 or None)"""
    global x
    r, c = (n - 1) // 4, (n - 1) % 4
    cell = f'<cell row="{r}" column="{c}" layer="1" seqsublayer="0" type="noteseq">'
    m = re.search(re.escape(cell) + r'(\s*<params )([^\n]*/>\s*)<sequence/>', x)
    prm = m.group(2).replace('dispmode="0"', f'dispmode="{disp}"').replace('seqpadmapdest="0"', f'seqpadmapdest="{dest}"') \
        .replace('seqplayenable="0"', 'seqplayenable="1"').replace('notestepcount="16"', f'notestepcount="{steps}"')
    ev = "".join(NOTE.format(s=t // 960, ch=f' chan="{ch}"' if ch else "", t=t, p=p, lc=max(1, ln // 960), n=ln,
                             v2=f' value2="{v2}"' if v2 else "") for t, p, ln, ch, v2 in sorted(events, key=lambda q: q[0]))
    x = x.replace(m.group(0), cell + m.group(1) + extra + prm + "<sequence>" + ev + "</sequence>")


HP = lambda k: 8 + k  # noqa: E731   hit pad index (row 2..3)
pads_ev = []
for st in range(16):
    if st % 4 == 0:
        pads_ev.append((st * 960, 0, 960, 0x100 | HP(0), None))                      # kick
    if st in (4, 12):
        pads_ev.append((st * 960, 0, 960, 0x100 | HP(1), 2 if st == 12 else None))   # snare, x2 on 12
    if st % 2 == 0:
        pads_ev.append((st * 960, 0, 960, 0x100 | HP(2), {6: 4, 14: 8}.get(st)))    # hats
    if st in (3, 11):
        pads_ev.append((st * 960, 0, 960, 0x100 | HP(3), 2))                          # perc x2
seq(1, 0, 16, pads_ev)


def eucl(k, n, rot=0):
    return [i for i in range(n) if ((i + rot) * k) % n < k]


eu_ev = [(i * 960, 0, 960, 0x100 | HP(4), None) for i in eucl(5, 16)] + \
        [(i * 960, 0, 960, 0x100 | HP(5), None) for i in eucl(3, 8, 1)] + [((i + 8) * 960, 0, 960, 0x100 | HP(5), None) for i in eucl(3, 8, 1)] + \
        [(i * 960, 0, 960, 0x100 | HP(6), None) for i in eucl(7, 16, 2)] + [(i * 960, 0, 960, 0x100 | HP(7), None) for i in eucl(4, 16, 3)]
seq(2, 0, 16, eu_ev, extra='euclid="1" ')
sl_order = [0, 1, 4, 3, 2, 5, 6, 7, 9, 8, 11, 10, 12, 15, 14, 13]                    # includes the Reversed / Glitch / Random slices
seq(3, 1, 16, [(k * 960, 36 + sl_order[k], 960, None, None) for k in range(16)], dest=4)
ch_order = [(k * 11 + (k // 4) * 5) % 32 for k in range(16)]
seq(4, 1, 16, [(k * 960, 36 + ch_order[k], 960, None, None) for k in range(16)], dest=5)
CHORDS = [(48, 51, 55, 58), (46, 50, 53, 57), (44, 48, 51, 55), (43, 47, 50, 53)]
for n, dest, oct_ in ((5, 0, 0), (6, 1, 12), (7, 2, -12)):
    seq(n, 1, 16, [(b * 3840, p + oct_, 3600, None, None) for b in range(4) for p in CHORDS[b]], dest=dest,
        extra='notesteplen="10" ')
x = x.replace('notesteplen="10" notesteplen="10"', 'notesteplen="10"')
# seq 8 (KEYS -> the Granular pad) is left empty: driven by this sequence, the pad played its first note ever and then no
# other (each later note-on ended the voice; direct pad notes retrigger fine). Open question, not this rig's: see GRAN below.
seq(8, 1, 16, [], dest=3)
seq(9, 1, 16, [(k * 960, (36, 36, 48, 36, 39, 36, 43, 41)[k % 8], 480, None, None) for k in range(16) if k % 2 == 0 or k in (3, 11)], dest=8)
rng = np.random.default_rng(3)
for n in range(10, 17):
    seq(n, 3, 16, [(k * 960, int(v), 960, None, None) for k, v in enumerate(rng.integers(1, 128, 16))])
if OUT:
    open(os.path.join(os.path.dirname(os.path.abspath(OUT)), "live_scene.xml"), "w").write(x)

assert s.request_load(x.encode())[0]
J3 = s.call(e.sym["j3_block"])[1]
AREA = J3 + 0x40


def wtcache():
    d = bytes(uc.mem_read(AREA, 0x40))
    return list(struct.unpack_from("<8b", d, 8)), list(d[16:24])


n = 0
while True:
    assert s.step(gui=True), s.b.crashes
    n += 1
    tb, fr = wtcache()
    if n > 80 and (all(any(tb[i] == w and fr[i] == 8 for i in range(8)) for w in (1, 4)) or n > 400):
        break
log(f"loaded, both tables drawn after {n} steps, cache {wtcache()}")
# master: Prism, Smash, Clipper (global store, read by comp.c / master.c every block)
for pid, v in ((0x1DB, 2), (0xB4, 7), (0x1EA, 600), (0x1EB, 400), (0x1B4, 1), (0x1B2, 400)):
    s.setting(SET, pid, v)
APPP = APP + 0x1840
pstore = lambda r, c: APPP + r * 0xF0 + c * 0x30  # noqa: E731
CHK = dict(slicer_mode=s.setting(pstore(1, 0), 0x8B), slicedir0=s.setting(pstore(1, 0), 0x114) & 0xFFFFFFFF,
           chop=s.setting(pstore(1, 1), 0x14D), clip_mode=s.setting(pstore(1, 2), 0x8B), clip_stretch=s.setting(pstore(1, 2), 0x14C),
           gran_mode=s.setting(pstore(0, 3), 0x8B), wt_unison=s.setting(pstore(0, 0), 0x164), wtA=s.setting(pstore(0, 0), 0x18B),
           wtB=s.setting(pstore(0, 1), 0x18B), osc=s.setting(pstore(0, 2), 0x13D),
           mfx=s.setting(SET, 0x1DB), comp=s.setting(SET, 0xB4), clipper=s.setting(SET, 0x1B4))
log("loaded settings", CHK)

# ---- the instrumentation that runs in every phase: feature markers, the streamer, the presented passes, note-ons
MARK = collections.Counter()
MARKS = ["wt_voice_read", "osc_render", "gran_grain_b2", "str_clip", "str_read_b2", "filter_voice_a", "filter_voice_b", "od_process",
         "munchi_process", "motion_block", "room", "crusher_run", "flanger_run", "prism_block", "smash_block", "clip_block",
         "lr_tick", "rt_play_b2", "seqsrc_tick", "fx34_mix_b2", "fxs_mix", "merge", "dir_read", "dir_fetch", "fetch_rev"]
# (two functions may share a name, one of them a file's own: the marker is the one the linker knows)
GLOBAL = {f[2]: int(f[0], 16) for f in (l.split() for l in subprocess.run(["arm-none-eabi-nm", "-g", fwrig.ELF], capture_output=True, text=True,
                                                                          check=True).stdout.splitlines()) if len(f) == 3}
for nm in MARKS:
    if nm in e.sym:
        a_ = GLOBAL.get(nm, e.sym[nm]) & ~1
        uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, k: MARK.__setitem__(k, MARK[k] + 1) if s.b.stage.startswith("audio") else None,
                    nm, begin=a_, end=a_)
# gran_voice: the granular voice's call of the grain renderer (0x08057db8, stock's own until 2.8's gran_grain took the call)
for nm, a_ in (("slice_spawn", 0x08065290), ("voice_attach", 0x0805623C), ("gran_voice", 0x08058086)):
    uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, k: MARK.__setitem__(k, MARK[k] + 1) if s.b.stage.startswith("audio") else None,
                nm, begin=a_, end=a_)
NOTE_ON = 0x0805CEF4
uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: MARK.__setitem__("note_on", MARK["note_on"] + 1), begin=NOTE_ON, end=NOTE_ON)
STOPS = {"n": 0}


def on_bcast(u, a, sz, _):
    if e.r8(u.reg_read(UC_ARM_REG_R1)) == 0x32:
        STOPS["n"] += 1


uc.hook_add(UC_HOOK_CODE, on_bcast, begin=0x0805F410, end=0x0805F410)
ST = {"obj": None, "calls": [], "partial": 0}


def h_strm(u, a, sz, _):
    sp = u.reg_read(UC_ARM_REG_SP)
    fidx, _l, _r, nfr = struct.unpack("<iIIi", bytes(u.mem_read(sp, 16)))
    ST["obj"] = u.reg_read(UC_ARM_REG_R0)
    ST["calls"].append((fidx, u.reg_read(UC_ARM_REG_R2) | (u.reg_read(UC_ARM_REG_R3) << 32), nfr))


uc.hook_add(UC_HOOK_CODE, h_strm, begin=0x08074A00, end=0x08074A00)
uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: ST.__setitem__("partial", ST["partial"] + 1), begin=0x08074B94, end=0x08074B94)


UNDLOG = []
DP = int(ENV("DP", "1"))         # disk-loop passes per audio block (1 = stream.py's cadence)
_disk1 = s.disk_step


def _disk_multi(count=400_000_000):
    ok = True
    for _ in range(DP):
        ok = ok and _disk1(count)
    return ok


s.disk_step = _disk_multi


def h_und(u, a, sz, _):
    last = ST["calls"][-1] if ST["calls"] else None
    UNDLOG.append((s.blocks, a, last))


for _a in (0x08074AD0, 0x08074CBC, 0x08074CCE, 0x08074CDE):
    uc.hook_add(UC_HOOK_CODE, h_und, begin=_a, end=_a)


def underruns():
    return e.r32(ST["obj"] + 0x8F70) if ST["obj"] else -1


def ahead():
    """the least frames loaded contiguously ahead of a streamed file's read position (stream.py's measure)"""
    o = ST["obj"]
    if o is None or not ST["calls"]:
        return -1
    raw = bytes(uc.mem_read(o, 0x267 * 0x1C + 4))
    have = collections.defaultdict(dict)
    for i in range(0x267):
        ent = raw[i * 0x1C:i * 0x1C + 0x20]
        f, ld = struct.unpack_from("<i", ent, 0x18)[0], ent[0x1F]
        if ld and f >= 0:
            have[f][struct.unpack_from("<I", ent, 0xC)[0]] = struct.unpack_from("<i", ent, 0x14)[0]
    out = []
    last = {}
    for f, pos, nfr in ST["calls"]:
        last[f] = pos
    for f, pos in last.items():
        ch, off = pos >> 13, pos & 0x1FFF
        a, c = 0, ch
        while c in have.get(f, {}):
            a += min(have[f][c], 8192) - (off if c == ch else 0)
            if have[f][c] < 8192:
                break
            c += 1
        out.append(a)
    return min(out) if out else -1


GUI = e.r32(GUI_PTR) & 0xFFFFFFFF
PRES = []
FG_CLUT = 0x52001400
GLASS, GCHG = [None, None], []      # per LTDC layer: the last presented surface + CLUT; this frame's glass changes


def present(u, a, sz, _):
    surf = u.reg_read(UC_ARM_REG_R0)
    buf, w, h = struct.unpack("<IHH", u.mem_read(surf, 8))
    ly, pic = u.reg_read(UC_ARM_REG_R1) & 1, bytes(u.mem_read(buf, w * h))
    PRES.append((ly, hashlib.sha1(pic).hexdigest()[:16]))
    g = hashlib.sha1(pic + bytes(u.mem_read(FG_CLUT, 1024))).hexdigest()[:16]
    if g != GLASS[ly]:
        GLASS[ly] = g
        GCHG.append((ly, g))


uc.hook_add(UC_HOOK_CODE, present, begin=0x0808F7E8, end=0x0808F7E8)
# GUI instructions (the DMA2D poll excluded) and, without the cycle model, audio instructions: one block hook
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
NC = {}
CNT = {"gui": 0, "audio": 0, "poll": 0, "audio_on": False}   # audio counted from phase A on (not in the warm-up)


GPROF = int(ENV("GPROF", "0"))      # per-function split of every GUI frame above this many instructions (0: off)
GTRACE, GINFO, LASTSPLIT = [], {}, {}


def blk(u, a, sz, _):
    st = s.b.stage
    if st == "gui":
        if a == 0x0807ABC2 and not CNT["poll"]:
            CNT["poll"] = u.reg_read(UC_ARM_REG_LR) & ~1
            if GPROF:
                GTRACE.append(None)
        if CNT["poll"]:
            if a != CNT["poll"]:
                return
            CNT["poll"] = 0
        k = NC.get((a, sz))
        if k is None:
            k = NC[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
        CNT["gui"] += k
        if GPROF:
            if (a, sz) not in GINFO:
                ins = list(md.disasm_lite(bytes(u.mem_read(a, sz)), a))
                GINFO[(a, sz)] = (bool(ins) and ins[-1][2] in ("bl", "blx"), a + sz)
            GTRACE.append((a, sz, k, u.reg_read(UC_ARM_REG_LR) & ~1))
    elif CNT["audio_on"] and st.startswith("audio"):
        k = NC.get((a, sz))
        if k is None:
            k = NC[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
        CNT["audio"] += k


uc.hook_add(UC_HOOK_BLOCK, blk)
uc.ctl_flush_tb()
FNAMES = {v & ~1: k for k, v in e.sym.items() if 0x08000000 <= v < 0x081E0000}


def gui_split(top=12):
    """the shadow call stack over the last GUI frame's trace: exclusive and inclusive instructions per function"""
    ex, inc = collections.Counter(), collections.Counter()
    stack, pcall, pend = [], False, None
    for t in GTRACE:
        if t is None:
            pcall = False
            continue
        a, sz, k, lr = t
        if pcall and lr == pend:
            stack.append((a, pend))
        else:
            for q in range(len(stack) - 1, -1, -1):
                if stack[q][1] == a:
                    del stack[q:]
                    break
        pcall, pend = GINFO[(a, sz)]
        ex[stack[-1][0] if stack else 0] += k
        for f in set(f for f, _ in stack):
            inc[f] += k
    nm = lambda f: FNAMES.get(f) or f"FUN_{f:08x}"  # noqa: E731
    return dict(excl=[(nm(f), n) for f, n in ex.most_common(top)], incl=[(nm(f), n) for f, n in inc.most_common(top)])


def midi_cc(num, val, ch=0):
    head = e.r32(MIDI_MGR + 0x204) & 0xFFFFFFFF
    for k, byte in enumerate((0xB0 | ch, num, val)):
        uc.mem_write(MIDI_MGR + ((head + k) & 0x1FF), bytes([byte]))
    e.w32(MIDI_MGR + 0x204, head + 3)


def pos():
    return struct.unpack("<q", bytes(uc.mem_read(ENG + 0x30, 8)))[0]


def rms(b):
    a = np.frombuffer(b, "<i4").astype(np.float64) if len(b) % 4 == 0 else np.zeros(1)
    return float(np.sqrt(np.mean(a * a)))


def find_seqs():
    mem = bytes(uc.mem_read(0xC0000000, 0x2000000))
    out, i, w_ = {}, 0, struct.pack("<I", 0x080D0744)
    while (i := mem.find(w_, i)) >= 0:
        if i % 4 == 0:
            sid = struct.unpack_from("<I", mem, i + 0x18)[0]
            if sid & ~0x303 == 0x10000:
                out[(sid >> 8 & 3, sid & 3)] = 0xC0000000 + i
        i += 4
    return out


SEQS = find_seqs()
assert len(SEQS) == 16, len(SEQS)


# ================================================================================================ the state split
def fork_run(fn):
    """fn() in a child process from this exact state; its result back"""
    sys.stdout.flush()
    rfd, wfd = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(rfd)
        try:
            res = ("ok", fn())
        except BaseException as ex:  # noqa: BLE001
            import traceback
            res = ("error", traceback.format_exc() + repr(ex))
        with os.fdopen(wfd, "wb") as f:
            f.write(pickle.dumps(res))
        os._exit(0)
    os.close(wfd)
    with os.fdopen(rfd, "rb") as f:
        data = f.read()
    os.waitpid(pid, 0)
    st, res = pickle.loads(data)
    if st != "ok":
        log("CHILD ERROR", res[-1500:])
        return None
    return res


# ================================================================================================ screens and edits
SCRM = fwrig.SCRATCH + 0xC00          # the scratch page is 0x1000 long (fwrig maps SCRATCH, 0x1000)


def view():
    return e.r32(GUI + 0x2B4) & 0xFFFFFFFF


def vt(obj, i):
    return e.r32((e.r32(obj) & 0xFFFFFFFF) + 4 * i) & 0xFFFFFFFF


def gcall(fn, *args):
    """a call on the GUI task's stack, counted as GUI work (stage gui, the DMA2D poll excluded)"""
    CNT["gui"] = 0
    GTRACE.clear()
    ok, r = s.call(fn, *args, on="gui", stage="gui")
    assert ok, s.b.crashes[-3:]
    LASTSPLIT["call"] = gui_split() if GPROF and CNT["gui"] > GPROF else None
    return CNT["gui"]


def screen(sid, ref=None, roll=None):
    """set_screen as the app does it (FUN_0809eaec); ref: the cell (APP + 0x10 / + 0x28); roll: (row, col) of the sequence
    the piano roll shows (APP + 0x10 / + 0x18, as test_stepmod.py's open_roll)"""
    if ref is not None:
        uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, ref))
        uc.mem_write(APP + 0x28, struct.pack("<H", ref))
    if roll is not None:
        for at in (0x10, 0x18):
            uc.mem_write(APP + at, struct.pack("<IH", TAG_REF, 0x100 | roll[0] << 4 | roll[1]))
    return gcall(0x0809EAEC, APP, sid, 0, 0)


def knob(obj, idx, counts, padid=0, handler=None):
    """the encoder message 0x32 {pad, knob, counts} into a view's message slot (vtable + 0x34), as the suites send it"""
    uc.mem_write(SCRM, struct.pack("<HHIHHHHhH", 0x32, 0, TAG_MSG, padid, 0, idx, 0, counts, 0) + bytes(12))
    return gcall(handler or vt(obj, 13), obj, SCRM)


ROWS_VT = 0x080F1284
PIANO = GUI + 0x45E40


def rows_of(v):
    if (e.r32(v) & 0xFFFFFFFF) != ROWS_VT:
        return []
    nr = e.r32(v + 0xD50 + 0x9868)
    return [struct.unpack("<H", uc.mem_read(v + 0xD50 + 0xE8 + k * 0x328 + 0x324, 2))[0] for k in range(min(max(nr, 0), 48))]


def corner_ids(v):
    return [e.r32(v + 0x670 + i * 0x2E0 + 0x14) & 0xFFFFFFFF for i in range(4)]


def big_ids(v, base=0x490):
    return [e.r32(v + base + i * 0x3D0 + 0x94) & 0xFFFF for i in range(8)]


def seq_events(r, c, layer=0):
    lst = APP + 0x1C00 + r * 0x370 + c * 0xB0 + layer * 0x2C + 0x18
    pool = e.r32(e.r32(lst + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
    n_ = e.r32(lst + 4)
    return hashlib.sha1(b"".join(bytes(uc.mem_read(pool + 0x18 * (e.r16((e.r32(lst) & 0xFFFFFFFF) + 2 * k) & 0x3FFF), 0x18))
                                 for k in range(max(0, min(n_, 600))))).hexdigest()[:12]


FXST = lambda ref: APP + 0x2FC0 + (ref >> 4 & 0xF) * 0x18  # noqa: E731   an FX cell's store (test_ccvis.py)


GRAN = {"on": False, "last": None}
# bar position (960 a beat): one block after steps 1 and 9, off 7.5 steps later. Not ON the bar line: a pad note posted in
# the block where the transport sits exactly on it was lost here (seq 8 still targets the pad; exp13.py: posted at
# position 3840 no voice, at 3846 a voice; INFERRED: the patterns' restart stops their pads' notes)
GRAN_EV = ((6, 0x42, 55), (1806, 0x43, 55), (1926, 0x42, 67), (3726, 0x43, 67))


def gran_tick():
    """the Granular pad played live (pad notes, as the Keys screen posts them): 55 just after the bar line for 7.5 steps,
    67 just after step 9 for 7.5 steps; off the root, so its resampler runs. Driven by the transport position, so it follows every
    branch that plays (phase A, the PLAYING tour and edits) and stays silent while STOPPED."""
    p = pos()
    if GRAN["on"] and GRAN["last"] is not None and p > GRAN["last"]:
        for at, typ, note in GRAN_EV:
            if (GRAN["last"] - at) // 3840 != (p - at) // 3840:
                s.pad_msg(typ, 0, 3, note, 100 if typ == 0x42 else 0)
    GRAN["last"] = p


def steps(nst, ge=1, cc=False):
    for k in range(nst):
        assert s.audio_block() and s.disk_step(), s.b.crashes[-3:]
        gran_tick()
        if k % ge == 0:
            assert s.gui_frame(), s.b.crashes[-3:]


def probe():
    out = {}
    for name, rc in (("WT A", (0, 0)), ("Slicer", (1, 0))):
        ref = rc[0] << 4 | rc[1]
        for sid in (0x14, 0x17, 0x18, 0x19, 0x1A, 0x1B, 0x1C, 0x1D, 0x13):
            screen(sid, ref=ref)
            steps(4)
            v = view()
            out[(name, hex(sid))] = dict(vt=hex(e.r32(v) & 0xFFFFFFFF), h13=hex(vt(v, 13)), rows=[hex(q) for q in rows_of(v)][:24],
                                         corners=[hex(q) for q in corner_ids(v)], big=[hex(q) for q in big_ids(v, 0xA5E8 + 0x40)])
            log(name, hex(sid), out[(name, hex(sid))])
    screen(0x23, ref=0x300)
    steps(4)
    v = view()
    log("delay 0x23", hex(e.r32(v) & 0xFFFFFFFF), hex(vt(v, 13)), [hex(q) for q in big_ids(v)])
    screen(2)
    steps(2)
    screen(0x12, roll=(0, 0))
    steps(4)
    log("roll", hex(view()), hex(PIANO), hex(e.r32(view()) & 0xFFFFFFFF), hex(vt(PIANO, 13)))




def rowsel(pid):
    """a pad page's rows list (view + 0xD50) with the row of `pid` selected, as the row-select encoder leaves it
    (test_monmode.py's turn / show_row): then the value encoder (message 0x32, knob 1) edits that row"""
    v = view()
    L = v + 0xD50
    ids = rows_of(v)
    k = ids.index(pid)
    for o in (0x986C, 0x9884):
        uc.mem_write(L + o, struct.pack("<I", k))
    gcall(0x080B9A68, L, k)
    gcall(0x080B9AB6, L)
    steps(2)


EDIT_DEFS = {
    # name: (setup, edit, applied-probe)
    "filter": (lambda: screen(0x18, ref=0x00), lambda: knob(view(), 1, 1200, padid=0x00), lambda: s.setting(pstore(0, 0), 0xC8)),
    "ratchet": (lambda: (screen(2), steps(2), screen(0x12, roll=(0, 0)), steps(4), knob(PIANO, 0, 400), steps(3)),
                lambda: knob(PIANO, 2, -400), lambda: seq_events(0, 0)),
    "euclid": (lambda: (screen(2), steps(2), screen(0x12, roll=(0, 1)), steps(4), knob(PIANO, 0, 400 * 12), steps(3)),
               lambda: knob(PIANO, 2, 400), lambda: seq_events(0, 1)),
    "slicedir": (lambda: (screen(0x19, ref=0x10), steps(2), rowsel(0x13C)), lambda: knob(view(), 1, 400),
                 lambda: s.setting(pstore(1, 0), 0x114)),
    "wtpos": (lambda: (screen(0x19, ref=0x00), steps(2), rowsel(0x192)), lambda: knob(view(), 1, 4000),
              lambda: s.setting(pstore(0, 0), 0x192)),
    "wttable": (lambda: (screen(0x19, ref=0x00), steps(2), rowsel(0x18B)), lambda: knob(view(), 1, 400),
                lambda: s.setting(pstore(0, 0), 0x18B)),
    "fxtype": (lambda: screen(0x23, ref=0x300), lambda: knob(view(), 0, -400 if DLY == "motion" else 400),
               lambda: s.setting(FXST(0x300), 0x197)),
}
TOUR = [("pads", 2, None, None), ("filter page", 0x18, 0x00, None), ("roll PADS", 0x12, None, (0, 0)), ("pads", 2, None, None),
        ("roll EUCLID", 0x12, None, (0, 1)), ("slicer POS", 0x19, 0x10, None), ("WT A main", 0x18, 0x00, None),
        ("WT A page", 0x19, 0x00, None), ("delay", 0x23, 0x300, None), ("pads", 2, None, None)]
STOCK_WORST_PAGE = 1_130_000


def frame_rec():
    """one step: an audio block, a disk pass, a GUI frame; its costs, its presented passes and glass, its audio"""
    PRES.clear()
    GCHG.clear()
    CNT["audio"] = 0
    m0, st0 = MARK["note_on"], STOPS["n"]
    assert s.audio_block(), s.b.crashes[-3:]
    gran_tick()
    a_i = CNT["audio"]
    out = s.out()
    assert s.disk_step(), s.b.crashes[-3:]
    CNT["gui"] = 0
    GTRACE.clear()
    assert s.gui_frame(), s.b.crashes[-3:]
    gp = gui_split() if GPROF and CNT["gui"] > GPROF else None
    return dict(gprof=gp, gui=CNT["gui"], pres=list(PRES), audio=a_i, rms=rms(out), ah=hashlib.sha1(out).hexdigest()[:12],
                notes=MARK["note_on"] - m0, stops=STOPS["n"] - st0, glass=(tuple(GLASS), tuple(GCHG)))


def run_edit(name, with_edit):
    setup, edit, probe_ = EDIT_DEFS[name]
    before = probe_()
    ecost = edit() if with_edit else 0
    fr = [frame_rec() for _ in range(FR)]
    return dict(before=before, after=probe_(), ecost=ecost, frames=fr)


TF = int(ENV("TF", "8"))                 # frames recorded after each page change of the tour


def tour_run(state):
    out = []
    PRES.clear()
    steps(2)
    last = None
    for nm, sid, ref, roll in TOUR:
        PRES.clear()
        sw = screen(sid, ref=ref, roll=roll)
        split = LASTSPLIT.get("call")
        fr = [frame_rec() for _ in range(TF)]
        vis = next((k + 1 for k, f in enumerate(fr) if f["pres"] and f["pres"] != last), None)
        last = fr[-1]["pres"] or last
        out.append(dict(page=nm, sid=sid, switch=sw, switch_split=split, frame_splits=[f["gprof"] for f in fr],
                        frames=[f["gui"] for f in fr], visible_at=vis, max_frame=max(f["gui"] for f in fr),
                        steady=int(np.median([f["gui"] for f in fr[2:]])), audio=[f["audio"] for f in fr],
                        pres=[f["pres"] for f in fr], glass=[f["glass"] for f in fr]))
        log(f"{state} page -> {nm:12s} switch {sw:>9,} frames {[f['gui'] for f in fr]} visible at frame {vis}")
    return out


def one_edit(state, name):
    """each edit from the same clean state (the parent's): its page set up in this child, then the control (A) and the
    edit (B) in two grandchildren. (Edits made one after another in one state interfere: after the Slicer's POS page,
    a later Filter turn on (0,0)'s knob page applied to no pad in this rig: the rows view keeps the POS page's rows.)"""
    setup, edit, probe_ = EDIT_DEFS[name]
    setup()
    steps(4)
    A = fork_run(lambda: run_edit(name, False))
    B = fork_run(lambda: run_edit(name, True))
    if A is None or B is None:
        return dict(error=True)
    vis = next((k + 1 for k in range(FR) if B["frames"][k]["pres"] != A["frames"][k]["pres"]), None)
    rr = [(b["rms"] / a["rms"]) if a["rms"] > 1e6 else 1.0 for a, b in zip(A["frames"], B["frames"])]
    r = dict(applied=B["before"] != B["after"], before=B["before"], after=B["after"], edit_gui=B["ecost"],
             gui_A=[f["gui"] for f in A["frames"]], gui_B=[f["gui"] for f in B["frames"]], visible_at=vis,
             splits_B=[f["gprof"] for f in B["frames"]], pres_A=[f["pres"] for f in A["frames"]],
             pres_B=[f["pres"] for f in B["frames"]], glass_B=[f["glass"] for f in B["frames"]],
             audio_A=[f["audio"] for f in A["frames"]],
             audio_B=[f["audio"] for f in B["frames"]], rms_ratio_min=min(rr), notes_A=sum(f["notes"] for f in A["frames"]),
             notes_B=sum(f["notes"] for f in B["frames"]), stops_B=sum(f["stops"] for f in B["frames"]),
             audio_same=[a["ah"] == b["ah"] for a, b in zip(A["frames"], B["frames"])])
    r["cut"] = r["stops_B"] > 0 or r["rms_ratio_min"] < 0.25 or abs(r["notes_B"] - r["notes_A"]) > 1
    log(f"{state} edit {name:8s} applied {r['applied']} ({r['before']} -> {r['after']}) edit call {r['edit_gui']:,} "
        f"frames A {r['gui_A']} B {r['gui_B']} visible at {vis}; audio max B {max(r['audio_B']):,} vs A {max(r['audio_A']):,}; "
        f"rms ratio min {r['rms_ratio_min']:.2f} notes {r['notes_A']}/{r['notes_B']} stops {r['stops_B']} cut {r['cut']}")
    return r


def edits_and_tour(state):
    CNT["audio_on"] = True
    res = {"tour": fork_run(lambda: tour_run(state)) or [], "edits": {}}
    for name in EDIT_DEFS:
        res["edits"][name] = fork_run(lambda: one_edit(state, name)) or dict(error=True)
    return res


# ================================================================================================ STOPPED (a fork: the boot's
# own transport stop is let happen)
def stopped_branch():
    XS0 = []
    uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: XS0.append(s.blocks), begin=0x08069A94, end=0x08069A94)
    uc.ctl_flush_tb()
    k = 0
    while k < WARM and not (XS0 and e.r8(ENG + 0x38) == 0 and k > 40):
        steps(1, ge=1)
        k += 1
    steps(8)
    log(f"STOPPED: transport stop at blocks {XS0[:3]}, playing flag {e.r8(ENG + 0x38)}, after {k} steps")
    return edits_and_tour("STOPPED")


STOPPED = fork_run(stopped_branch) if EDITS else None

# ================================================================================================ PLAYING
XS = []
e.stub(0x08069A94, lambda: XS.append(s.blocks))
w = 0
BART = 3840                     # the engine clock (ENG + 0x30, = FUN_08069c94's tick): 960 a beat, a bar = 3840 = 703 blocks
LEAD = 96                       # the sequences start on the transport's 2nd bar line, ~LEAD ticks after the warm-up ends
while w < WARM and not (XS and pos() >= BART - LEAD):
    assert s.audio_block() and s.disk_step(), s.b.crashes[-3:]
    if w % GE == 0:
        assert s.gui_frame(), s.b.crashes[-3:]
    w += 1
log(f"warm-up {w} blocks: transport position {pos()} ticks, playing {e.r8(ENG + 0x38)}, stop events held at {XS}")
log(f"view after the load: {view():#x} vtable {e.r32(view()) & 0xFFFFFFFF:#x} (0x80f19a4 = the splash), countdown {e.r32(APP + 0x8CB4)}")
# the GUI leaves the load's splash for the page played on (PAGE=pads: the pad grid, stock's main page; roll: seq 1's PADS roll)
PAGE = ENV("PAGE", "pads")
screen(2)
steps(2)
if PAGE == "roll":
    screen(0x12, roll=(0, 0))
    steps(2)
log(f"phase A page {PAGE}: view vtable {e.r32(view()) & 0xFFFFFFFF:#x}")
for k in sorted(SEQS):
    q = SEQS[k]
    uc.mem_write(q + 0x58, b"\1")
    uc.mem_write(q + 0x30, b"\1")
    uc.mem_write(q + 0x60, b"\0")
    uc.mem_write(q + 0xC20, struct.pack("<I", q + 0x320))
uc.mem_write(ENG + 0x148, struct.pack("<f", 0.5))
s.setting(SET, 0x145, 0)
assert s.audio_block()
now = struct.unpack("<q", uc.mem_read(ENG, 8))[0]
s.call(0x08069C94, 0x24063F00, ENG, now & 0xFFFFFFFF, now >> 32, on="audio")
tk = struct.unpack("<q", uc.mem_read(0x24063F00, 8))[0]
# on the bar line: a 16-step pattern then loops on the transport's next bar line with no gap (started off the grid, as
# before 26 Dec, each pattern waited for the bar line after its end: most of the second bar was silent)
START = BART - pos()
assert 20 < START < 400, (START, pos())
log(f"sequences start {START} ticks ({START / (BPM * 960 / 60 / SR * 128):.1f} blocks) after phase A's first block, on the bar line")
for k in sorted(SEQS):
    q = SEQS[k]
    uc.mem_write(q + 0x320 + 0x38, struct.pack("<q", tk + START))
    uc.mem_write(q + 0x320 + 0x14, b"\0\0\0\0")
GRAN["on"], GRAN["last"] = True, pos()
s.pad_msg(0x42, 1, 2, 60, 100)            # the Clip
s.pad_msg(0x42, 1, 3, 60, 100)            # the stem
cm = None
if CYC:
    sys.path.insert(0, CYCDIR)
    import cycles
    cm = cycles.Model(s, keep_funcs=10 ** 6)
    cm.tags = lambda: {}
RES, GF = [], []
BAR = 704                                   # blocks in a bar at 128 BPM (703.1)
AH, SH = hashlib.sha256(), hashlib.sha256()
AHB = [hashlib.sha256() for _ in range((NB + BAR - 1) // BAR)]
und0, part0 = underruns(), ST["partial"]
for b in range(NB):
    if b % CCEVERY == 0:
        v = (b // CCEVERY) % 64
        midi_cc(74, 2 * (v if v < 32 else 63 - v))
    mk0 = dict(MARK)
    ST["calls"].clear()
    CNT["audio"] = 0
    CNT["audio_on"] = not CYC
    st0 = STOPS["n"]
    assert s.audio_block(), s.b.crashes[-3:]
    a_i = CNT["audio"]
    gran_tick()
    ob = s.out()
    AH.update(ob)
    AHB[b // BAR].update(ob)
    assert s.disk_step(), s.b.crashes[-3:]
    g = None
    gp = None
    if b % GE == 0:
        CNT["gui"] = 0
        GTRACE.clear()
        PRES.clear()
        assert s.gui_frame(), s.b.crashes[-3:]
        g = CNT["gui"]
        GF.append(g)
        SH.update(repr(PRES).encode())
        if GPROF and g > GPROF:
            gp = gui_split()
            log(f"blk {b}: GUI frame {g:,}: {gp}")
    rec = dict(i=b, gui=g, mk={k: v - mk0.get(k, 0) for k, v in MARK.items() if v - mk0.get(k, 0)}, und=underruns() - und0,
               part=ST["partial"] - part0, ahead=ahead(), stops=STOPS["n"] - st0, gprof=gp)
    if cm:
        cb = cm.blocks[-1]
        rec.update(instr=cb["instr"], core=cb["core"], ev=cb["ev"])
    else:
        rec.update(instr=a_i)
    RES.append(rec)
    if b % 200 == 0:
        log(f"blk {b}: instr {rec['instr']:,} gui {g} und {rec['und']} part {rec['part']} ahead {rec['ahead']} mk {rec['mk']}")
I = np.array([r["instr"] for r in RES])
summary = dict(blocks=NB, instr_mean=float(I.mean()), instr_p50=float(np.median(I)), instr_p99=float(np.percentile(I, 99)),
               instr_max=int(I.max()), instr_argmax=int(I.argmax()), max_over_mean=float(I.max() / I.mean()),
               underruns=RES[-1]["und"], partial=RES[-1]["part"], min_ahead=min((r["ahead"] for r in RES if r["ahead"] >= 0), default=-1),
               stops=sum(r["stops"] for r in RES), crashes=len(s.b.crashes), gui_mean=float(np.mean(GF)), gui_max=int(max(GF)),
               gui_over_stock_worst=int(sum(1 for g in GF if g > STOCK_WORST_PAGE)), checks=CHK,
               feature_calls={k: int(sum(r["mk"].get(k, 0) for r in RES)) for k in MARKS + ["slice_spawn", "voice_attach", "gran_voice", "note_on"]},
               audio_sha=AH.hexdigest()[:16], audio_sha_per_bar=[h.hexdigest()[:16] for h in AHB], screen_sha=SH.hexdigest()[:16],
               page=PAGE, missing_markers=[k for k in MARKS if k not in e.sym])
if cm:
    SDR = np.array([r["ev"][cycles.EV.index("SD_RD_MISS")] for r in RES])
    summary.update(sdram_reads_mean=float(SDR.mean()), sdram_reads_max=int(SDR.max()))
    calib = json.load(open(os.path.join(CYCDIR, "runs", "scene2pad_1500.json")))["blocks"][303:1500]
    fams = {}
    for fam in ("mem", "sdram", "core"):
        P, xfit = cycles.calibrate(calib, fam)
        c = np.array([cycles.cost(cb, P) for cb in cm.blocks]) / cycles.BLOCK_CYC
        fams[fam] = dict(x=xfit, mean=float(c.mean()), p99=float(np.percentile(c, 99)), max=float(c.max()), argmax=int(c.argmax()))
        if fam == CAL:
            PC, C = P, c
    summary["unit_pct"] = fams
    for r, cb, cc in zip(RES, cm.blocks, C):
        r["pct"] = round(float(cc) * 100, 2)
    order = list(np.argsort(-C))
    med = int(np.argsort(C)[len(C) // 2])
    worst = order[:TOPK]

    def fsplit(cb):
        return {k: (float(v[0]), float(cycles.fn_cost(v, PC))) for k, v in cb["_funcs"].items()}
    medf = fsplit(cm.blocks[med])
    agg = collections.defaultdict(lambda: [0.0, 0.0])
    for i in worst:
        for k, (ins, cyc) in fsplit(cm.blocks[i]).items():
            agg[k][0] += ins / len(worst)
            agg[k][1] += cyc / len(worst)
    top = sorted(agg.items(), key=lambda kv: -kv[1][1])[:15]
    summary["worst_blocks"] = [dict(i=int(i), pct=round(float(C[i]) * 100, 1), instr=RES[i]["instr"], mk=RES[i]["mk"]) for i in worst]
    summary["median_block"] = dict(i=med, pct=round(float(C[med]) * 100, 1), instr=RES[med]["instr"])
    summary["worst_top_functions"] = [dict(fn=k, instr=round(v[0]), cyc=round(v[1]), pct_of_block=round(v[1] / cycles.BLOCK_CYC * 100, 2),
                                           vs_median_instr=round(v[0] - medf.get(k, (0, 0))[0]),
                                           vs_median_cyc=round(v[1] - medf.get(k, (0, 0))[1])) for k, v in top]
    fn_tot = sorted(((k, float(v[0]) / NB, float(cycles.fn_cost(v, PC)) / NB) for k, v in cm.fn_tot.items()), key=lambda t: -t[2])[:25]
    summary["mean_top_functions"] = [dict(fn=k, instr=round(a), cyc=round(c_)) for k, a, c_ in fn_tot]
    # instruction-worst blocks too (what the emulator alone sees)
    oi = list(np.argsort(-I))[:5]
    summary["worst_by_instr"] = [dict(i=int(i), instr=int(I[i]), pct=RES[i]["pct"], mk=RES[i]["mk"],
                                      top=sorted(((k, int(v[0])) for k, v in cm.blocks[i]["_funcs"].items()), key=lambda t: -t[1])[:8])
                                 for i in oi]
    cm.audio_block = None
    s.audio_block = cm._orig
log("PHASE A", json.dumps({k: v for k, v in summary.items() if k not in ("worst_top_functions", "mean_top_functions", "worst_by_instr")}))
if cm:
    for t in summary["worst_top_functions"][:TOPK]:
        log(f"  worst-block fn {t['fn'][:34]:34s} instr {t['instr']:>8,} cyc {t['cyc']:>9,} ({t['pct_of_block']:.1f} % blk) "
            f"vs median +{t['vs_median_instr']:,} instr +{t['vs_median_cyc']:,} cyc")
PLAYING = edits_and_tour("PLAYING") if EDITS else None
OUT and json.dump(dict(params=dict(DP=DP, NB=NB, WARM=WARM, GE=GE, DLY=DLY, STR=STR, CYC=CYC, CAL=CAL, FR=FR, CCEVERY=CCEVERY, BPM=BPM, warm=w),
               summary=summary, undlog=UNDLOG[:2000], blocks=RES, gui_frames=GF, playing=PLAYING, stopped=STOPPED), open(OUT, "w"), default=str)


def edit_flags(res, state):
    out = []
    if not res:
        return out
    for nm, r in res["edits"].items():
        if r.get("error"):
            out.append(f"{state}:{nm}:error")
            continue
        if not r["applied"]:
            out.append(f"{state}:{nm}:not-applied")
        if r["visible_at"] != 1:
            out.append(f"{state}:{nm}:visible@{r['visible_at']}")
        if max(r["gui_B"] + [r["edit_gui"]]) > STOCK_WORST_PAGE:
            out.append(f"{state}:{nm}:frame>{STOCK_WORST_PAGE}")
        if r["cut"]:
            out.append(f"{state}:{nm}:cut?")
    for t in res["tour"]:
        if t["max_frame"] > STOCK_WORST_PAGE:
            out.append(f"{state}:page {t['page']}:{t['max_frame']:,}")
    return out


u = summary.get("unit_pct", {}).get(CAL, {})
print(f"SUMMARY live_scene NB={NB} DLY={DLY}: audio instr mean {summary['instr_mean']:,.0f} p99 {summary['instr_p99']:,.0f} max "
      f"{summary['instr_max']:,} (x{summary['max_over_mean']:.2f}); unit est ({CAL}) mean {u.get('mean', 0) * 100:.1f} % p99 "
      f"{u.get('p99', 0) * 100:.1f} % max {u.get('max', 0) * 100:.1f} %; SDRAM reads mean {summary.get('sdram_reads_mean', 0):,.0f}; "
      f"underruns {summary['underruns']} partial {summary['partial']} min ahead {summary['min_ahead']}; GUI mean {summary['gui_mean']:,.0f} "
      f"max {summary['gui_max']:,} (>{STOCK_WORST_PAGE:,}: {summary['gui_over_stock_worst']}); flags "
      f"{edit_flags(PLAYING, 'P') + edit_flags(STOPPED, 'S')}; crashes {summary['crashes']} [{time.time() - t0:.0f}s]")


# ================================================================================================ the checks
STOCK_WORST = 1_130_000          # stock's worst page change (GUI instructions): no frame or edit above it, ever
MUST = ["wt_voice_read", "osc_render", "gran_grain_b2", "str_clip", "str_read_b2", "filter_voice_a", "filter_voice_b",
        "od_process", "motion_block", "room", "crusher_run", "flanger_run", "prism_block", "smash_block", "clip_block", "lr_tick",
        "rt_play_b2", "seqsrc_tick", "fx34_mix_b2", "fxs_mix", "merge", "dir_read", "fetch_rev", "slice_spawn", "voice_attach",
        "gran_voice", "note_on"]


def pins():
    p = {"audio_sha": summary["audio_sha"], "screen_sha": summary["screen_sha"],
         "audio": [round(summary["instr_mean"]), round(summary["instr_p99"]), summary["instr_max"]],
         "gui": [round(summary["gui_mean"]), summary["gui_max"]], "stream": [summary["underruns"], summary["partial"]]}
    for st, res in (("S", STOPPED), ("P", PLAYING)):
        for k, t in enumerate((res or {}).get("tour", [])):
            p[f"{st}:page{k}:{t['page']}"] = [t["switch"]] + t["frames"]
            p[f"{st}:page{k}:{t['page']}:px"] = hashlib.sha1(repr(t["glass"]).encode()).hexdigest()[:16]
        for nm, r in (res or {}).get("edits", {}).items():
            if not r.get("error"):
                p[f"{st}:edit:{nm}"] = [r["edit_gui"]] + r["gui_B"]
                p[f"{st}:edit:{nm}:px"] = hashlib.sha1(repr(r["glass_B"]).encode()).hexdigest()[:16]
    return p


BASE = {
    "audio_sha": "3cba4da454ac1003",
    "screen_sha": "afd6972fc1af19e1",
    "audio": [792558, 1044997, 1166414],
    "gui": [45776, 82210],
    "stream": [0, 0],
    "S:page0:pads": [404, 163135, 13502, 13502, 13502, 13502, 13502, 13671, 13579],
    "S:page0:pads:px": "23f7458bacc2c7b4",
    "S:page1:filter page": [92, 422837, 22897, 22923, 22855, 22857, 22843, 22829, 22829],
    "S:page1:filter page:px": "86e56334cca7d21a",
    "S:page2:roll PADS": [3623, 288342, 206405, 206633, 206405, 206405, 206405, 206574, 206482],
    "S:page2:roll PADS:px": "6cdb3fac3210f949",
    "S:page3:pads": [404, 161427, 13570, 13596, 13528, 13530, 13516, 13502, 13502],
    "S:page3:pads:px": "d870bf99211d5e78",
    "S:page4:roll EUCLID": [5757, 246764, 15408, 15408, 15408, 15408, 15408, 15577, 15485],
    "S:page4:roll EUCLID:px": "bbaceae069f69104",
    "S:page5:slicer POS": [92, 245927, 20687, 20713, 20645, 20647, 20633, 20619, 20619],
    "S:page5:slicer POS:px": "501d2671080b6d3d",
    "S:page6:WT A main": [92, 419366, 22829, 22829, 22829, 22829, 22829, 22998, 22906],
    "S:page6:WT A main:px": "78648bbb09a12090",
    "S:page7:WT A page": [92, 270404, 22957, 22983, 22915, 22917, 22903, 22889, 22889],
    "S:page7:WT A page:px": "03fc5efae2d09479",
    "S:page8:delay": [89, 234945, 12139, 12139, 12139, 12139, 12139, 12308, 12216],
    "S:page8:delay:px": "1a156aa38b524826",
    "S:page9:pads": [404, 161246, 13570, 13596, 13528, 13530, 13516, 13502, 13502],
    "S:page9:pads:px": "d870bf99211d5e78",
    "S:edit:filter": [3271, 396491, 22829, 22829, 22829, 22998, 22906, 22987, 22897],
    "S:edit:filter:px": "0dc158c9793e45aa",
    "S:edit:ratchet": [606, 206545, 206547, 206533, 206519, 206519, 206519, 206519, 206747],
    "S:edit:ratchet:px": "20e3fe1695d65865",
    "S:edit:euclid": [18396, 186322, 15436, 15422, 15408, 15408, 15408, 15408, 15636],
    "S:edit:euclid:px": "f863a17c0bd43d51",
    "S:edit:slicedir": [5580, 244728, 20696, 20777, 20687, 20713, 20645, 20647, 20633],
    "S:edit:slicedir:px": "968c677ffaec3b84",
    "S:edit:wtpos": [5910, 242090, 22966, 23047, 22957, 22983, 22915, 22917, 22903],
    "S:edit:wtpos:px": "e2b04b88a269177f",
    "S:edit:wttable": [5037, 195402, 23088, 933102, 979085, 976702, 167644, 929321, 979033],
    "S:edit:wttable:px": "952b2b9797e39c85",
    "S:edit:fxtype": [37142, 222579, 12139, 12139, 12139, 12308, 12216, 12297, 12207],
    "S:edit:fxtype:px": "e431897d1f087dfb",
    "P:page0:pads": [404, 174833, 37687, 37927, 37893, 37943, 37681, 37469, 37989],
    "P:page0:pads:px": "25df11eb42dae336",
    "P:page1:filter page": [92, 431400, 22825, 22825, 22825, 22825, 22825, 22825, 22825],
    "P:page1:filter page:px": "a2054f93f6a8245a",
    "P:page2:roll PADS": [3623, 295034, 206482, 206563, 207813, 206499, 206431, 206433, 206419],
    "P:page2:roll PADS:px": "528adbbde5b1b1a6",
    "P:page3:pads": [404, 175008, 37348, 37372, 37218, 36788, 37053, 37373, 37409],
    "P:page3:pads:px": "d613e1abc0f844e7",
    "P:page4:roll EUCLID": [5757, 249453, 15610, 15691, 15601, 15627, 15559, 174117, 180847],
    "P:page4:roll EUCLID:px": "6958a84b38e10059",
    "P:page5:slicer POS": [92, 245799, 20619, 20619, 20619, 20619, 20619, 20619, 20619],
    "P:page5:slicer POS:px": "654d3cf7a7c19e9c",
    "P:page6:WT A main": [92, 428034, 22902, 22983, 22893, 22919, 22851, 22853, 22839],
    "P:page6:WT A main:px": "d761fafbe82cadf2",
    "P:page7:WT A page": [92, 278739, 22885, 22885, 22885, 22885, 22885, 22885, 251766],
    "P:page7:WT A page:px": "9cebc091f30dd505",
    "P:page8:delay": [89, 235138, 12216, 12297, 12207, 12233, 12165, 12167, 12153],
    "P:page8:delay:px": "b2bb3ae7424f4592",
    "P:page9:pads": [404, 177312, 39970, 40282, 40340, 40400, 40462, 40518, 40090],
    "P:page9:pads:px": "951a4e6f07415504",
    "P:edit:filter": [3271, 405142, 22893, 22919, 22851, 22853, 22839, 23053, 22825],
    "P:edit:filter:px": "a4b3035c5cc77479",
    "P:edit:ratchet": [606, 206519, 206519, 206519, 206519, 206519, 206688, 206596, 206677],
    "P:edit:ratchet:px": "460179f579ada3e6",
    "P:edit:euclid": [18396, 188943, 15533, 15533, 15533, 15533, 15702, 15610, 15691],
    "P:edit:euclid:px": "c5f824d2b796bf05",
    "P:edit:slicedir": [5580, 244611, 20633, 20847, 20619, 20619, 20619, 20619, 20619],
    "P:edit:slicedir:px": "266d97d9b6596a17",
    "P:edit:wtpos": [5910, 251038, 22899, 23113, 22885, 22885, 22885, 22885, 22885],
    "P:edit:wtpos:px": "07d6644ee69e4e28",
    "P:edit:wttable": [5037, 224089, 23021, 1004378, 979013, 976604, 167614, 929289, 979015],
    "P:edit:wttable:px": "be83677dff739f74",      # 2.12: the title bar reads R39%, R38% before (a few KB more held); no other pixel moved
    "P:edit:fxtype": [37142, 222761, 12207, 12233, 12165, 12167, 12153, 12367, 12139],
    "P:edit:fxtype:px": "0bbcd5a661d06842"
}
# (key, index): (extra instructions, the owner's reason). Pad (0,0)'s Main page (screen 0x18) opened, twice in the tour,
# and its Filter turned: 2.7's grey needles (LFO 2 on Filter, LFO 3 on Res) are on the glass in every one of these 48
# frames; each figure is that frame's cost over BASE as measured on the 2.7 tree (frames 1..8; 0: no more than BASE). With
# the needles off (ccvis.c grey_build, a scratch build) no frame costs more than BASE. The ~149k / ~169k ones are the
# frames where a needle moves (a partial redraw, as a turned knob's)
_GREY = "2.7's grey needle on screen 0x18 (owner, 26 and 27 Dec 2026)"
ACCEPTED = {(key, k + 1): (v, _GREY) for key, vs in {
    "S:page1:filter page": (854, 1183, 1181, 1198, 1190, 169619, 1198, 1198),
    "S:page6:WT A main": (901, 1198, 1198, 169688, 169684, 1198, 1224, 169688),
    "S:edit:filter": (0, 169438, 1198, 1198, 1224, 169424, 1180, 169401),
    "P:page1:filter page": (39, 506, 506, 148851, 148825, 506, 506, 506),
    "P:page6:WT A main": (50, 148833, 488, 491, 489, 148847, 148843, 503),
    "P:edit:filter": (0, 491, 148632, 506, 498, 148646, 506, 148657),
}.items() for k, v in enumerate(vs) if v}
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {detail}"))
    fails += 0 if cond else 1


P = pins()
if ENV("LB_PIN", "0") == "1":
    print("PINS " + json.dumps(P))
    sys.exit(0)
fc = summary["feature_calls"]
check("the scene loaded as built (Slicer + Directions, ChopShop, Clip STR, Granular, WT Unison 5 x 2, Osc, Prism, Smash, "
      "Clipper)", CHK == dict(slicer_mode=2, slicedir0=3229926532, chop=1, clip_mode=1, clip_stretch=STR, gran_mode=3,
                             wt_unison=1, wtA=2, wtB=5, osc=3, mfx=2, comp=7, clipper=1), CHK)
check("every feature's entry reached during the bar", all(fc.get(k, 0) > 0 for k in MUST) and not summary["missing_markers"],
      ([k for k in MUST if not fc.get(k)], summary["missing_markers"]))
check("no crash, no stop broadcast during the bar", summary["crashes"] == 0 and summary["stops"] == 0,
      (summary["crashes"], summary["stops"]))
check("audio bit-identical to BASE over the bar (sha256 of the 720 blocks' output)", P["audio_sha"] == BASE["audio_sha"],
      (P["audio_sha"], BASE["audio_sha"]))
check("the pad grid's presented frames pixel-identical to BASE over the bar", P["screen_sha"] == BASE["screen_sha"],
      (P["screen_sha"], BASE["screen_sha"]))
over = []
for key, v in P.items():
    if key.endswith(":px") or key.endswith("_sha"):
        continue
    b = BASE.get(key)
    if b is None or len(b) != len(v):
        over.append((key, "no BASE"))
        continue
    for k, (n, m) in enumerate(zip(v, b)):
        if n > m + ACCEPTED.get((key, k), (0, ""))[0]:
            over.append((key, k, n, m, n - m))
check("no audio block (mean, p99, max), GUI frame, page change or live edit costs more than BASE (+ ACCEPTED: the "
      "grey needles on screen 0x18); "
      "stream underruns / partial reads at most BASE", not over, over[:8])
px = [k for k in P if k.endswith(":px") and P[k] != BASE.get(k)]
check("every page change's and every edit's presented frames pixel-identical to BASE", not px, px[:8])
big = [(k, max(v)) for k, v in P.items() if not k.endswith(":px") and (":page" in k or ":edit:" in k) and max(v) > STOCK_WORST]
check(f"no page switch, frame or edit above stock's worst page change ({STOCK_WORST:,} instructions)", not big, big[:6])
for st, res in (("STOPPED", STOPPED), ("PLAYING", PLAYING)):
    bad = []
    for nm, r in (res or {}).get("edits", {"none": {"error": True}}).items():
        if r.get("error") or not r["applied"] or r["visible_at"] != 1 or r["cut"]:
            bad.append((nm, r.get("error"), r.get("applied"), r.get("visible_at"), r.get("cut")))
    check(f"{st}: every live edit applied, on screen at the next frame, nothing cut (no stop broadcast, the same "
          f"note-ons, RMS kept)", not bad, bad)
    tv = [(t["page"], t["visible_at"]) for t in (res or {}).get("tour", []) if t["visible_at"] != 1]
    check(f"{st}: every page change on screen at its first frame", res is not None and not tv, tv)
print(f"     audio instructions mean {summary['instr_mean']:,.0f} p99 {summary['instr_p99']:,.0f} max {summary['instr_max']:,} "
      f"(BASE {BASE['audio']}); GUI mean {summary['gui_mean']:,.0f} max {summary['gui_max']:,} (BASE {BASE['gui']}); "
      f"{time.time() - t0:.0f} s")
print(f"{fails} failure(s)")
sys.exit(1 if fails else 0)
