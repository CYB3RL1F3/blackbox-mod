"""FX3 (crusher) and FX4 (flanger): the DSP on the Mac, the firmware's storage, audio routing and page in emulation.

DSP (src/fx/crusher.c, src/fx/flanger.c built here with clang, as they are in bank 2):
  - silence in gives exact silence out (every crusher setting, the flanger at every feedback); the crusher at Bits 16,
    Crush 0, Drive 0, Gain 0 dB is the input bit for bit; its hold phase carries over (blocks of 128 = one long block)
  - Bits 1 + Crush 100 % + Drive 100 %: finite, bounded, no DC left once the input stops (exact 0 within a hold)
  - flanger at Feedback +95 % and -95 %, 60 s of full-scale noise: finite and bounded, then decays below -120 dBFS
  - no clicks on knob jumps: Gain -24 -> +12 dB ramps across the block; Depth / Feedback / Delay jumps move the
    output no more than a few times the static case's largest sample step
  - the knobs' Rate / Delay steps: default 0.30 Hz / 3.0 ms, monotonic, 8 characters at most
Firmware (fwrig: real boot, real loader / writer, the audio task's block, the GUI task's frames):
  - the 24 ids are registered (bank 2) with their names; a preset's fx3* / fx4* / fx34s* values land in FX cell rows 3 /
    4 and are written back; a preset without them (stock 3.1.9's) gives the defaults (sends 0)
  - all sends 0: Out 1 / 2 / 3 bit-identical to the same run with bank 2 erased (where every hook is stock's); sends on:
    the wet is added (FX3 only, FX4 only, both); sends back to 0: identical again once the tails end
  - the page: the FX button's order Grid -> FX 3 / FX 4 -> XY -> EQ -> Grid (fx34_next); page 2's cells carry ids
    0x330 / 0x340; a knob's value (the knob object's 0x3d post) sets the picked pad's FX 3 / FX 4 send in rows 3 / 4
    through stock's set path, not its FX 1 / FX 2; page 1 is stock's; the knob screen on row 3 has exactly four knobs
    (Bits, Crush, Drive, Gain) headed CRUSHER
  - bank 2 erased: rows 3 / 4 stay as stock leaves them and the grid keeps stock's vtable
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import ctypes
import os
import re
import struct
import subprocess

import numpy as np

import fwrig
from fwrig import APP, SCRATCH

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


# ---------------------------------------------------------------- the DSP on the Mac
LIB = "out/libfx34.dylib"
subprocess.run(["clang", "-O2", "-shared", "-fPIC", "-Isrc", "-Wno-unknown-pragmas", "-o", LIB, "src/fx/crusher.c", "src/fx/flanger.c"],
               check=True)
lib = ctypes.CDLL(os.path.abspath(LIB))
FL_LINE = 2048
CS = ctypes.c_byte * 64
FS_ = ctypes.c_byte * (64 + 8 * FL_LINE)
P = ctypes.POINTER(ctypes.c_float)


def run(kind, knobs_per_block, l, r, n=128):
    """process l / r (float32 arrays) in blocks of n; knobs_per_block(i) -> 4 ints"""
    st = CS() if kind == "c" else FS_()
    (lib.crusher_reset if kind == "c" else lib.flanger_reset)(st)
    fn = lib.crusher_run if kind == "c" else lib.flanger_run
    l, r = np.array(l, np.float32), np.array(r, np.float32)
    for b in range(0, len(l), n):
        k = (ctypes.c_int32 * 4)(*knobs_per_block(b // n))
        ll, rr = l[b:b + n].copy(), r[b:b + n].copy()
        fn(st, k, ll.ctypes.data_as(P), rr.ctypes.data_as(P), len(ll))
        l[b:b + n], r[b:b + n] = ll, rr
    return l, r


rng = np.random.default_rng(7)
N = 48000
sine = (0.8 * np.sin(2 * np.pi * 440 * np.arange(N) / 48000)).astype(np.float32)
zero = np.zeros(N, np.float32)
quiet = all(np.all(run("c", lambda i, k=k: k, zero, zero)[0] == 0) for k in
            ([12, 250, 0, 0], [1, 1000, 1000, 12000], [16, 0, 0, 0], [4, 600, 500, -24000]))
quiet = quiet and all(np.all(run("f", lambda i, k=k: k, zero, zero)[1] == 0) for k in ([30, 500, 950, 36], [69, 1000, -950, 0]))
check("silence in -> exact silence out (crusher at four settings, flanger at +-95 % feedback)", quiet)
by = run("c", lambda i: [16, 0, 0, 0], sine, -sine)
check("crusher at Bits 16, Crush 0, Drive 0, Gain 0 dB: the input bit for bit", np.array_equal(by[0], sine) and
      np.array_equal(by[1], -sine))
a = run("c", lambda i: [8, 600, 300, 0], sine, sine, 128)[0]
b = run("c", lambda i: [8, 600, 300, 0], sine, sine, 1024)[0]
check("crusher: the hold phase carries over between blocks (128-frame blocks = 1024-frame blocks)", np.array_equal(a, b))
noise = rng.uniform(-1, 1, N).astype(np.float32)
x = np.concatenate([noise, zero[:4800]])
y = run("c", lambda i: [1, 1000, 1000, 0], x, x)[0]
tail = y[N + 64:]
check("Bits 1 + Crush 100 % + Drive 100 %: finite, |y| <= 1, mean small, exact 0 once the input stops (one hold)",
      np.all(np.isfinite(y)) and np.abs(y).max() <= 1.0 and abs(float(y[:N].mean())) < 0.05 and np.all(tail == 0),
      (np.abs(y).max(), float(y[:N].mean()), np.abs(tail).max()))
for fb in (950, -950):
    sixty = np.tile(noise, 60)
    l, r = run("f", lambda i: [45, 800, fb, 40], np.concatenate([sixty, np.zeros(5 * N, np.float32)]),
               np.concatenate([sixty, np.zeros(5 * N, np.float32)]))
    check(f"flanger Feedback {fb / 10:+.0f} %, 60 s of full-scale noise: finite, bounded, then decays (5 s) below -120 dB",
          np.all(np.isfinite(l)) and np.abs(l).max() < 25 and np.abs(l[-N // 2:]).max() < 1e-6,
          (np.abs(l).max(), np.abs(l[-N // 2:]).max()))
dc = np.full(1024, 0.1, np.float32)
g = run("c", lambda i: [16, 0, 0, -24000 if i < 4 else 12000], dc, dc)[0]
step = np.abs(np.diff(g[512 - 1:640])).max()
check("crusher Gain -24 -> +12 dB in one block: a ramp across the block, no jump",
      step < 0.1 * (10 ** 0.6 - 10 ** -1.2) / 128 * 1.5 and abs(g[640] - 0.1 * 10 ** 0.6) < 0.005, (step, g[640]))


def maxstep(knobs):
    l, _ = run("f", knobs, sine[:9600], sine[:9600])
    return np.abs(np.diff(l[2000:])).max()


static = maxstep(lambda i: [30, 500, 300, 36])
for name, kn in (("Depth 0 <-> 100 %", lambda i: [30, 1000 * (i % 2), 300, 36]),
                 ("Feedback -95 <-> +95 %", lambda i: [30, 500, 950 if i % 2 else -950, 36]),
                 ("Delay 3.0 <-> 4.8 ms", lambda i: [30, 500, 300, 36 + 5 * (i % 2)])):
    m = maxstep(kn)
    check(f"flanger {name} every block: no click (largest sample step {m:.3f} <= 4 x the static {static:.3f})",
          m <= 4 * static, m)

# the feedback path is soft-clipped: |in| <= 1 gives |out| <= 1 + 0.95 (a linear loop would build up to 1 / (1 - 0.95))
lim = max(np.abs(run("f", lambda i: [45, 800, fb, 40], np.tile(noise, 4), np.tile(noise, 4))[0]).max() for fb in (950, -950))
check(f"flanger: the feedback is soft-clipped (full-scale noise at +-95 %: largest |out| {lim:.3f} <= 1.95)", lim <= 1.9501, lim)
# the delay never goes under one sample: an impulse never comes out on its own sample (0.1 ms, Depth 100 %, 10 Hz LFO)
imp = np.zeros(N, np.float32)
at = np.arange(37, N, 301)
imp[at] = 1.0
il, ir = run("f", lambda i: [69, 1000, 0, 0], imp, imp)
check("flanger: the delay is at least one sample (Delay 0.1 ms, Depth 100 %: no impulse out on its own sample, at any "
      "LFO phase)", np.all(il[at] == 0) and np.all(ir[at] == 0) and np.abs(il).max() > 0.5, (il[at].max(), ir[at].max()))
# Drive in or out in one block: the clipper fades across the block (a quiet tone: 0 dB vs +36 dB into the clipper)
soft = (0.01 * np.sin(2 * np.pi * 440 * np.arange(9600) / 48000)).astype(np.float32)
loud = np.abs(np.diff(run("c", lambda i: [16, 0, 1000, 0], soft, soft)[0][2000:])).max()
flip = np.abs(np.diff(run("c", lambda i: [16, 0, 1000 * (i % 2), 0], soft, soft)[0][2000:])).max()
check(f"crusher Drive 0 <-> 100 % every block: no click (largest step {flip:.4f} <= 2 x Drive 100 %'s {loud:.4f})",
      flip <= 2 * loud, (flip, loud))
src = open("src/fx/fl_tables.inc").read()
rates = re.findall(r'"([^"]+Hz)"', src)
delays = re.findall(r'"([^"]+ms)"', src)
vals = lambda t: [float(v) for v in re.search(r"%s\[\d+\] = \{([^}]*)\}" % t, src).group(1).replace("f", "").split(",") if v.strip()]  # noqa: E731
rv, dv = vals("fl_rate_hz"), vals("fl_delay_ms")
check("Rate: 70 steps 0.020 Hz .. 10 Hz, step 30 (the default) 0.30Hz; Delay: 54 steps 0.10 .. 15 ms, step 36 3.0ms; "
      "monotonic, 8 characters at most",
      len(rates) == len(rv) == 70 and len(delays) == len(dv) == 54 and rates[30] == "0.30Hz" and delays[36] == "3.0ms"
      and rv[0] == 0.02 and rv[-1] == 10 and dv[0] == 0.1 and dv[-1] == 15 and all(b > a for a, b in zip(rv, rv[1:]))
      and all(b > a for a, b in zip(dv, dv[1:])) and max(map(len, rates + delays)) <= 8)

# ---------------------------------------------------------------- the firmware
R3, R4 = APP + 0x2FC0 + 3 * 0x18, APP + 0x2FC0 + 4 * 0x18
SEND = [0x150, 0x151, 0x152, 0x153, 0x154, 0x155, 0x156, 0x157, 0x158, 0x159, 0x15A, 0x15B, 0x177, 0x178, 0x179, 0x17A]
KNOBS3, KNOBS4 = [(0x166, 12), (0x167, 250), (0x168, 0), (0x169, 0)], [(0x16A, 30), (0x16B, 500), (0x16C, 300), (0x16D, 36)]
OUTS = [(0x149, 0), (0x14A, 0), (0x148, 0), (0x14B, 15)]    # the OUT page: Level 0 dB, Low Cut Off, Output Out 1, Hi Cut Off
WAV = fwrig.wav16(48000, seed=1)


def entries(s, st):
    n = struct.unpack("<H", bytes(s.uc.mem_read(st + 0xA, 2)))[0]
    ent = s.e.r32(st + 4) & 0xFFFFFFFF
    return [struct.unpack("<Hxxi", bytes(s.uc.mem_read(ent + 8 * i, 8))) for i in range(n)]


def boot(b2):
    s = fwrig.Sim(fwrig.IMAGE, b2, {"Kick.wav": WAV, "Click.wav": fwrig.wav16(96, seed=3)})
    assert s.ok, s.b.crashes
    ran, one, booted = s.save_project()
    assert ran and one
    s.settle(3)
    x = booted.decode()
    for q in range(4):
        m = re.search(rf'<cell row="0" column="{q}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>', x)
        x = x.replace(m.group(0), f'<cell row="0" column="{q}" layer="0" filename="\\\\Kit\\\\Kick.wav" type="sample">\n'
                                  f'{m.group(1)}<params {m.group(2)}/>')
    return s, x


def with_fx(x, p3="", p4=""):
    x = x.replace('<cell row="3" layer="3" type="null">\n            <params/>',
                  f'<cell row="3" layer="3" type="null">\n            <params {p3}/>')
    return x.replace('<cell row="4" layer="3" type="null">\n            <params/>',
                     f'<cell row="4" layer="3" type="null">\n            <params {p4}/>')


def load(s, x):
    assert s.request_load(x.encode())[0]
    for k in range(60):
        assert s.step(gui=k % 4 == 0), s.b.crashes


def play(s, blocks=40, log=None):
    for q in range(4):
        s.pad_msg(0x42, 0, q, 60, 100)
    out = []
    for k in range(blocks):
        if log is not None:
            st_reads[0] = 0
        assert s.audio_block(), s.b.crashes
        if log is not None:
            log.append(st_reads[0])
        out.append(s.out())
        if k % 4 == 0:
            assert s.gui_frame(), s.b.crashes
    return b"".join(out)


s, x = boot(True)
e = s.e
reg = e.r32(0x2401F4FC) & 0xFFFFFFFF


def xml_name(pid):
    a = e.r32(reg + pid * 0x1C + 0x18) & 0xFFFFFFFF
    return bytes(s.uc.mem_read(a, 16)).split(b"\0")[0].decode() if a else None


names = {pid: xml_name(pid) for pid, _ in KNOBS3 + KNOBS4}
names.update({pid: xml_name(pid) for pid in SEND})
check("the 24 ids are registered with bank 2 live: fx3bits .. fx4delay, fx34s1 .. fx34s16",
      [names[p] for p, _ in KNOBS3 + KNOBS4] == ["fx3bits", "fx3crush", "fx3drive", "fx3gain", "fx4rate", "fx4depth",
                                                  "fx4feedback", "fx4delay"]
      and [names[p] for p in SEND] == [f"fx34s{q + 1}" for q in range(16)], names)
stock_ids = {int(v, 16) for v in open("research/stock_param_ids.txt").read().splitlines() if v and not v.startswith("#")}
check("none of the 24 is an id stock registers", not ({p for p, _ in KNOBS3 + KNOBS4} | set(SEND)) & stock_ids)
d3, d4 = entries(s, R3), entries(s, R4)
check("after the boot: rows 3 / 4 hold the four knobs first, then the sixteen sends, then the OUT page's Level 0 dB, Low "
      "Cut Off, Output Out 1 (the routing before the page), Hi Cut Off (as the delay's: the wet as before), all at their defaults",
      d3 == KNOBS3 + [(p, 0) for p in SEND] + OUTS and d4 == KNOBS4 + [(p, 0) for p in SEND] + OUTS, (d3[-5:], d4[-5:]))
load(s, x)
quiet_b2 = play(s)
x2 = with_fx(x, 'fx3bits="4" fx3crush="900" fx34s1="800" fx34s16="1000" fxouthicut="7"', 'fx4rate="60" fx34s2="700" fxouthicut="3"')
load(s, x2)
d3, d4 = dict(entries(s, R3)), dict(entries(s, R4))
check("a preset's values land in rows 3 / 4 (Bits 4, Crush 90 %, FX 3 sends 1 / 16, Rate step 60, FX 4 send 2, Hi Cut 7 / 3)",
      (d3[0x166], d3[0x167], d3[0x150], d3[0x17A], d4[0x16A], d4[0x151], d4[0x150], d3.get(0x14B), d4.get(0x14B)) ==
      (4, 900, 800, 1000, 60, 700, 0, 7, 3),
      (d3, d4))
ran, one, saved = s.save_project()
y = saved.decode()
m3 = re.search(r'<cell row="3" layer="3" type="null">\s*<params ([^/]*)/>', y)
m4 = re.search(r'<cell row="4" layer="3" type="null">\s*<params ([^/]*)/>', y)
check("... and are written back (savexml) in rows 3 / 4's <params>",
      bool(m3 and m4) and 'fx3bits="4"' in m3.group(1) and 'fx34s1="800"' in m3.group(1) and 'fx4rate="60"' in m4.group(1)
      and 'fx34s2="700"' in m4.group(1) and 'fxouthicut="7"' in m3.group(1) and 'fxouthicut="3"' in m4.group(1),
      (m3 and m3.group(1)[:200], m4 and m4.group(1)[:200]))
load(s, x)
check("a preset without them (stock 3.1.9's rows 3 / 4: type=\"null\", empty <params>) gives the defaults",
      entries(s, R3) == KNOBS3 + [(p, 0) for p in SEND] + OUTS and entries(s, R4) == KNOBS4 + [(p, 0) for p in SEND] + OUTS)

# audio: the wet goes in with sends on, and goes away again
# 2.5: fxs_mod34 only for a send with an LFO / SEQ slot (none here), and the FX cells' knobs read where they were found
# (the entries of rows 3 / 4 read, from the second block on: 2 words a knob, 7 knobs an effect; up to 2.4 each read
# walked the store from the top)
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ        # noqa: E402
from unicorn.arm_const import UC_ARM_REG_PC                # noqa: E402
_m = re.search(r"\n \.text\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+) out/obj/fx34\.o", open("out/cave.map").read())
FX34_LO, FX34_HI = int(_m.group(1), 16), int(_m.group(1), 16) + int(_m.group(2), 16)   # fx34.c's code (not the Hi Cut's)
mod34 = [0]
s.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: mod34.__setitem__(0, mod34[0] + 1), begin=e.sym["fxs_mod34"] & ~1,
              end=e.sym["fxs_mod34"] & ~1)
st_reads = [0]
for row in (R3, R4):
    ent0 = e.r32(row + 4) & 0xFFFFFFFF
    s.uc.hook_add(UC_HOOK_MEM_READ, lambda u, acc, a, sz, v, _: st_reads.__setitem__(0, st_reads[0] + 1)
                  if s.b.stage == "audio" and FX34_LO <= u.reg_read(UC_ARM_REG_PC) < FX34_HI else None,
                  begin=ent0, end=ent0 + 8 * 110 - 1)
outs, per_block = {}, {}
for name, p3, p4 in (("FX3", 'fx3bits="6" fx3crush="600" fx3drive="300" fx34s1="1000" fx34s2="1000"', ""),
                     ("FX4", "", 'fx4feedback="900" fx34s1="1000" fx34s3="1000"'),
                     ("both", 'fx34s1="1000" fx34s4="1000"', 'fx34s1="1000" fx34s4="1000"')):
    load(s, with_fx(x, p3, p4))
    mod34[0] = 0
    log = []
    outs[name] = play(s, log=log)
    per_block[name] = max(log[2:])
import hashlib                                              # noqa: E402
OUTS_24 = "d0df5a46072d9684"                                      # the three runs' Out 1-3, taken on 2.4's build
dig = hashlib.sha256(b"".join(outs[k] for k in ("FX3", "FX4", "both"))).hexdigest()[:16]
check("2.5: sends to FX3, FX4 and both give 2.4's Out 1-3 bit for bit (40 blocks each, digest taken on 2.4)",
      dig == OUTS_24, dig)
check(f"2.5: no send here has an LFO / SEQ slot, so fxs_mod34 is never called (2.4: for every send of every pad, every "
      f"block): {mod34[0]} calls", mod34[0] == 0, mod34[0])
check(f"2.5: the FX cells' stores: at most 2 x 7 words read an effect a block once their knobs were found (largest: {per_block})",
      all(0 < v <= 28 for v in per_block.values()), per_block)
load(s, x)
for k in range(400):                                   # the tails end (the flanger's feedback at 30 %)
    assert s.audio_block(), s.b.crashes
    if k % 8 == 0:
        assert s.gui_frame(), s.b.crashes
after = play(s)
s0, x0 = boot(False)
check("bank 2 erased: rows 3 / 4 stay as stock leaves them (empty), the grid keeps stock's vtable",
      entries(s0, R3) == [] and entries(s0, R4) == [])
load(s0, x0)
off = play(s0)
check("all sends 0: Out 1 / 2 / 3 bit-identical to the same run with bank 2 erased (every hook stock's)",
      quiet_b2 == off, (len(quiet_b2), len(off)))
for name, o in outs.items():
    d = np.abs(np.frombuffer(o, np.int32).astype(np.int64) - np.frombuffer(quiet_b2, np.int32))
    check(f"sends to {name}: its wet is added to the output ({np.count_nonzero(d)} samples differ, largest {d.max()})",
          np.count_nonzero(d) > 1000)
j3 = s.call(e.sym["j3_block"])[1] & 0xFFFFFFFF
J3 = {}                                                   # src/core/j3.h's offsets, so this follows the layout
for k, v in re.findall(r"#define (J3_\w+) (\([^)]*\)|\S+)", open("src/core/j3.h").read()):
    J3[k] = eval(re.sub(r"\b(0x[0-9a-fA-F]+|\d+)u\b", r"\1", v), {}, J3)
run_tail = bytes(s.uc.mem_read(j3 + J3["J3_FX34"] + 166, 4))   # offsetof(struct fx34, run), arm-none-eabi: run[2], tail[2]
check("sends back to 0 and the tails ended: both effects idle, the output bit-identical to the first run again",
      after == quiet_b2 and run_tail == bytes(4), run_tail.hex())


# a short hit (96 frames) sent to FX 4 at Delay 15 ms (720 frames: the hit and a silent block fit in the line before its
# echo): the echo is heard after the pad has gone quiet (the tail runs on while the line still holds it, not cut at the
# first silent block). On a fresh boot of its own, so nothing else sounds.
sx = lambda a: ((a.astype(np.int64) & 0xFFFFFF) ^ 0x800000) - 0x800000   # noqa: E731
xc = re.sub(r'filename="[^"]*Kick\.wav" type="sample"', 'filename="" type="samtempl"', x)   # the other pads empty
xc = xc.replace('<cell row="0" column="0" layer="0" filename="" type="samtempl">',
                '<cell row="0" column="0" layer="0" filename="\\\\Kit\\\\Click.wav" type="sample">', 1)


s1 = boot(True)[0]


def hit(xx, blocks=14):
    load(s1, xx)
    s1.pad_msg(0x42, 0, 0, 60, 100)
    o = []
    for k in range(blocks):
        assert s1.audio_block(), s1.b.crashes
        o.append(sx(np.frombuffer(s1.out(), np.int32)))
        if k % 4 == 0:
            assert s1.gui_frame(), s1.b.crashes
    return np.array(o)


dry = hit(xc)
echo = np.abs(hit(with_fx(xc, "", 'fx4delay="53" fx4depth="0" fx4feedback="0" fx34s1="1000"')) - dry).max(axis=1)
pk = np.abs(dry).max()
check(f"FX 4, a 96-frame hit, Delay 15 ms: nothing for 5 blocks, then its echo at the hit's level (blocks "
      f"{echo.tolist()}, the hit {pk})", echo[:5].max() == 0 and 0.8 * pk < echo[5:7].max() < 1.2 * pk
      and echo[8:].max() == 0, (echo.tolist(), pk))

# the page
s.settle(2)
gui = e.r32(0x24002E6C) & 0xFFFFFFFF
V = gui + 0x6BD40
s.call(0x0809EAEC, APP, 0x30, 0, 0)
for k in range(3):
    assert s.step(), s.b.crashes
vt = e.r32(V) & 0xFFFFFFFF
order = [0x30]
for k in range(4):
    order.append(s.call(e.sym["fx34_next"], order[-1])[1])
    s.call(0x0809EAEC, APP, order[-1], 0, 0)
    for j in range(2):
        assert s.step(), s.b.crashes
check("the FX button's order: Grid -> FX 3 / FX 4 (the grid again) -> XY -> EQ -> Grid", order == [0x30, 0x30, 0x37, 0x36, 0x30],
      [hex(v) for v in order])
check("the grid's vtable is ours (J3 block) with bank 2 live", 0xC0000000 <= vt < 0xC4000000, hex(vt))
s.call(e.sym["fx34_next"], 0x30)
for j in range(2):
    assert s.step(), s.b.crashes
check("page 2: the FX cells carry rows 3 / 4's ids (0x330 / 0x340)",
      (e.r16(V + 0x1A34 + 0x38), e.r16(V + 0x1BD4 + 0x38)) == (0x330, 0x340))


def notify(kind, ref=0, value=0, pid=0):
    s.uc.mem_write(SCRATCH + 0x7A0, struct.pack("<HHIHHiii", kind, 0, 0x080CFBA4, ref, 0, value, pid, 0))
    return s.call(e.r32((e.r32(V) & 0xFFFFFFFF) + 0x30) & 0xFFFFFFFF, V, SCRATCH + 0x7A0)


s.uc.mem_write(SCRATCH + 0x300, struct.pack("<IHH", 0x080EAF38, 0x01, 0))
pad = s.call(0x08098D0C, APP, SCRATCH + 0x300)[1] & 0xFFFFFFFF
notify(3, 0x01)
for j in range(2):
    assert s.step(), s.b.crashes
notify(0x3D, value=600, pid=0xD9)
notify(0x3D, value=400, pid=0xDA)
for j in range(2):
    assert s.step(), s.b.crashes
d3, d4 = dict(entries(s, R3)), dict(entries(s, R4))
check("page 2, pad 2 picked: the top-left knob sets its FX 3 send (600), the top-right its FX 4 send (400); its FX 1 / "
      "FX 2 stay 0", (d3[0x151], d4[0x151], s.setting(pad, 0xD9), s.setting(pad, 0xDA)) == (600, 400, 0, 0),
      (d3[0x151], d4[0x151], s.setting(pad, 0xD9), s.setting(pad, 0xDA)))
# Save: the app's block is copied into the disk task's save block (FUN_08090a48: FUN_08090704(disk + 0x2c0, app)), which
# the writer prints
DISK = fwrig.DISK_OBJ
s.call(0x08090704, e.r32(DISK + 0x2C0) & 0xFFFFFFFF, APP + 0x1840)
s.uc.mem_write(SCRATCH + 0x100, b"0:/Projects/Boot/preset.xml\0")
ok, r = s.call(e.sym["savexml"], SCRATCH + 0x100, e.r32(DISK + 0x2B0), e.r32(DISK + 0x2B4), e.r32(DISK + 0x2C0), on="disk",
               count=2_000_000_000)
saved = s.card.written.pop(b"0:/Projects/Boot/preset.xml", b"").decode()
m3 = re.search(r'<cell row="3" layer="3" type="null">\s*<params ([^/]*)/>', saved)
m4 = re.search(r'<cell row="4" layer="3" type="null">\s*<params ([^/]*)/>', saved)
check("... through stock's set path, and saved: the save copy of the project carries them",
      ok and r == 1 and bool(m3 and m4) and 'fx34s2="600"' in m3.group(1) and 'fx34s2="400"' in m4.group(1),
      (ok, r, m3 and m3.group(1)[:120]))
s.call(e.sym["fx34_next"], 0x30)
s.call(0x0809EAEC, APP, 0x30, 0, 0)
for j in range(2):
    assert s.step(), s.b.crashes
notify(3, 0x01)
notify(0x3D, value=700, pid=0xD9)
for j in range(2):
    assert s.step(), s.b.crashes
check("page 1 is stock's: the same knob sets FX 1 (700), FX 3 stays 600",
      (s.setting(pad, 0xD9), dict(entries(s, R3))[0x151]) == (700, 600))
LIST = SCRATCH + 0x800
s.uc.mem_write(LIST, bytes(0x200))
s.uc.mem_write(SCRATCH + 0x300, struct.pack("<IHH", 0x080EAF38, 0x330, 0))
s.call(e.sym["master_list"], APP, SCRATCH + 0x300, LIST, 0)
cnt = e.r32(LIST)
ids = [e.r16(LIST + 4 + 12 * i) for i in range(cnt if 0 <= cnt <= 47 else 0)]
check("row 3's knob page (the page builder on cell 0x330) lists exactly its four knobs: Bits, Crush, Drive, Gain (the "
      "sends are not knobs)", ids == [0x166, 0x167, 0x168, 0x169], [hex(i) for i in ids])
s.uc.mem_write(APP + 0x28, struct.pack("<H", 0x330))
s.call(0x0809EAEC, APP, 0x23, 0, 0)
for j in range(4):
    assert s.step(), s.b.crashes
view = e.r32(gui + 0x2B4) & 0xFFFFFFFF
head = bytes(s.uc.mem_read(view + 0x3AC + 0x65, 12)).split(b"\0")[0]
check("INFO on FX 3: stock's knob screen on row 3, headed CRUSHER", e.r16(view + 0x367C) == 0x330 and head == b"CRUSHER",
      (hex(e.r16(view + 0x367C)), head))
s.uc.mem_write(SCRATCH + 0x300, struct.pack("<IHH", 0x080EAF38, 0x340, 0))
s.call(e.sym["master_list"], APP, SCRATCH + 0x300, LIST, 0)
cnt = e.r32(LIST)
ids = [e.r16(LIST + 4 + 12 * i) for i in range(cnt if 0 <= cnt <= 47 else 0)]
check("row 4's knob page lists exactly its four knobs: Rate, Depth, Feedback, Delay",
      ids == [0x16A, 0x16B, 0x16C, 0x16D], [hex(i) for i in ids])
s.call(0x0809EAEC, APP, 0x30, 0, 0)                          # the FX 3 / FX 4 page (the FX button from FX 1 / FX 2)
s.call(e.sym["fx34_next"], 0x30)
for j in range(2):
    assert s.step(), s.b.crashes
page2_cells = (e.r16(V + 0x1A34 + 0x38), e.r16(V + 0x1BD4 + 0x38))
s.uc.mem_write(APP + 0x28, struct.pack("<H", 0x340))
s.call(0x0809EAEC, APP, 0x23, 0, 0)
for j in range(4):
    assert s.step(), s.b.crashes
view = e.r32(gui + 0x2B4) & 0xFFFFFFFF
head = bytes(s.uc.mem_read(view + 0x3AC + 0x65, 12)).split(b"\0")[0]
check("INFO on FX 4: stock's knob screen on row 4, headed FLANGER", e.r16(view + 0x367C) == 0x340 and head == b"FLANGER",
      (hex(e.r16(view + 0x367C)), head))
s.call(e.sym["master_back"], APP, 0x30, 0, 0)              # BACK on the knob screen (bl @0x080a3220)
for j in range(4):
    assert s.step(), s.b.crashes
check("BACK: the FX 3 / FX 4 page again (the grid, its FX cells rows 3 / 4's)",
      page2_cells == (0x330, 0x340) and e.r32(APP + 0x8CA4) & 0xFF == 0x30 and (e.r16(V + 0x1A34 + 0x38), e.r16(V + 0x1BD4 + 0x38)) == (0x330, 0x340),
      (hex(e.r32(APP + 0x8CA4) & 0xFF), hex(e.r16(V + 0x1A34 + 0x38)), hex(e.r16(V + 0x1BD4 + 0x38))))

# ---------------------------------------------------------------- FX3 / FX4's OUT page, as FX 1 / FX 2's (fxout.c)
def knobs(ref):
    s.uc.mem_write(SCRATCH + 0x300, struct.pack("<IHH", 0x080EAF38, ref, 0))
    s.uc.mem_write(LIST, bytes(0x200))
    s.call(e.sym["master_list"], APP, SCRATCH + 0x300, LIST, 0)
    cnt = e.r32(LIST)
    return [e.r16(LIST + 4 + 12 * i) for i in range(cnt if 0 <= cnt <= 47 else 0)]


def screen(ref):
    s.uc.mem_write(APP + 0x28, struct.pack("<H", ref))
    s.call(0x0809EAEC, APP, 0x23, 0, 0)
    for j in range(4):
        assert s.step(), s.b.crashes
    v = e.r32(gui + 0x2B4) & 0xFFFFFFFF
    return v, text(v + 0x3AC), text(v + 0x70), e.r32(v + 0x70 + 0x14) & 0xFFFFFFFF


def text(w):
    return bytes(s.uc.mem_read(w + 0x65, 12)).split(b"\0")[0]


def tab(v):                                                 # a tap on the knob screen's first tab (fxout.c fxout_tap)
    s.uc.mem_write(SCRATCH + 0x340, struct.pack("<H", 1) + bytes(10) + struct.pack("<I", 0x7E01) + bytes(16))
    s.call(e.sym["fx_screen_child"], v, SCRATCH + 0x340)
    for j in range(4):
        assert s.step(), s.b.crashes
    return screen(e.r16(v + 0x367C))


v3 = screen(0x330)
check("FX 3's knob screen: its first tab reads OUT and carries the OUT tab's id (0x7e01), as the delay's / reverb's",
      v3[2:] == (b"OUT", 0x7E01), v3)
o3 = tab(v3[0])
check("a tap on it: the OUT page, Level / Low Cut / Output / Hi Cut (FX 1's four), headed CRSH OUT, the tab reads FX",
      knobs(0x330) == [0x149, 0x14A, 0x148, 0x14B] and o3[1:] == (b"CRSH OUT", b"FX", 0x7E01), (knobs(0x330), o3))
b3 = tab(o3[0])
check("another tap: the knobs again (Bits, Crush, Drive, Gain), headed CRUSHER, the tab reads OUT",
      knobs(0x330) == [0x166, 0x167, 0x168, 0x169] and b3[1:] == (b"CRUSHER", b"OUT", 0x7E01), (knobs(0x330), b3))
o4 = tab(screen(0x340)[0])
check("FX 4: the same (FLNG OUT, Level / Low Cut / Output / Hi Cut)", knobs(0x340) == [0x149, 0x14A, 0x148, 0x14B] and o4[1] == b"FLNG OUT",
      (knobs(0x340), o4))
w3 = screen(0x330)
check("opening another cell drops the OUT page (fxout_open): FX 3 opens on its knobs",
      w3[1:3] == (b"CRUSHER", b"OUT") and knobs(0x330)[0] == 0x166, w3)
s.call(e.sym["master_back"], APP, 0x30, 0, 0)
for j in range(4):
    assert s.step(), s.b.crashes

# the audio: FX3 neutral (Bits 16, no Crush / Drive, Gain 0 dB: its wet is the send), pad 1 sent at 100 %
xc = x.replace("Kick.wav", "Click.wav")                    # a 96-frame hit: every run starts from silence
N3 = 'fx3bits="16" fx3crush="0" fx3drive="0" fx3gain="0" fx34s1="1000"'


# the wet FX 3 hands stock's "bus += bus" (FUN_0804da6c) each block, and the bus it goes into, read at that call
from unicorn import UC_HOOK_CODE                            # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1  # noqa: E402
J3 = s.call(e.sym["j3_block"])[1] & 0xFFFFFFFF            # struct fx34's wet bus is in the J3 block, as nothing else mixed
calls = []


def on_mix(uc, addr, size, user):
    dst, src = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)
    if 0 <= src - J3 < 0x4000:
        n, lp, rp = struct.unpack("<III", bytes(uc.mem_read(src + 4, 12)))
        wet_at.add(lp)
        wet_at.add(rp)
        calls.append((dst, calls_prev[-1] if calls_prev else 0,
                      np.frombuffer(bytes(uc.mem_read(lp, 4 * n)) + bytes(uc.mem_read(rp, 4 * n)), np.float32)))
    calls_prev.append(dst)


calls_prev, wet_at = [], set()
s.uc.hook_add(UC_HOOK_CODE, on_mix, begin=0x0804DA6C, end=0x0804DA6C)


def cc(num, val):                                           # a CC's 0..1 copy in stock's CC table, channel 1
    midi = e.r32(0x240445D0) & 0xFFFFFFFF
    t = e.r32(midi + 0x2B4) & 0xFFFFFFFF
    s.uc.mem_write(t + num * 8 + 4, struct.pack("<f", val))


def measure(xx, ccv=None):
    """FX 3's first wet block after the hit: (the bus it went into, the bus the reverb's return went into, L + R)"""
    load(s, xx)
    if ccv is not None:
        cc(20, ccv)
    calls.clear()
    play(s, 4)
    return calls[0] if calls else (0, 0, np.zeros(0, np.float32))


res = {}
for name, extra in (("out1", ""), ("o2", ' fxoutdest="1"'), ("o3", ' fxoutdest="2"'), ("lvl", ' fxoutlevel="6000"'),
                    ("cut", ' fxoutlowcut="8"'), ("zero", ' fxoutlevel="0" fxoutlowcut="0" fxoutdest="0"'),
                    ("hc", ' fxouthicut="5"'), ("hc2", ' fxouthicut="5"'), ("hcoff", ' fxouthicut="15"')):
    res[name] = measure(with_fx(xc, N3 + extra))
w0 = res["out1"][2].astype(np.float64)
ratio = float(np.dot(res["lvl"][2], w0) / np.dot(w0, w0)) if np.any(w0) else 0.0
check(f"Level +6 dB: FX 3's wet x {ratio:.4f} (10^(6/20) = 1.9953; the first block: no ramp from an earlier gain)",
      w0.size >= 128 and np.any(w0) and abs(ratio - 1.9953) < 0.001, ratio)
co = [float(v[:-1]) for v in re.findall(r"-?\d+\.\d+(?:e-?\d+)?f",
                                       open("src/fx/fxout_coef.inc").read().split("static const float fxout_coef")[1])[:40]]
b0, b1, b2, a1, a2 = co[35:40]                              # [0][7]: 600 Hz at 48 kHz


def hp(x):
    y, z1, z2 = np.zeros_like(x), 0.0, 0.0
    for k, v in enumerate(x):
        y[k] = b0 * v + z1
        z1, z2 = b1 * v - a1 * y[k] + z2, b2 * v - a2 * y[k]
    return y


n0 = w0.size // 2
want = np.concatenate([hp(w0[:n0]), hp(w0[n0:])])
err = float(np.max(np.abs(res["cut"][2] - want))) if res["cut"][2].size == w0.size else 1.0
check(f"Low Cut 600 Hz: FX 3's wet through fxout.c's 600 Hz biquad, from rest (largest error {err:.2e})",
      err < 1e-5 * max(1e-9, float(np.max(np.abs(w0)))) and not np.array_equal(res["cut"][2], res["out1"][2]), err)
d1, d2, d3 = res["out1"][0], res["o2"][0], res["o3"][0]
check(f"Output: Out 1 = the bus the reverb's return goes into ({d1:#x} = {res['out1'][1]:#x}); Out 2 / Out 3 two others "
      f"({d2:#x}, {d3:#x}), the wet the same", d1 and d1 == res["out1"][1] and len({d1, d2, d3}) == 3 and
      np.array_equal(res["o2"][2], res["out1"][2]) and np.array_equal(res["o3"][2], res["out1"][2]))
check("Level 0 dB, Low Cut Off, Output Out 1 written out = a preset without them (the same wet into the same bus)",
      res["zero"][0] == d1 and np.array_equal(res["zero"][2], res["out1"][2]))
hk = [float(v[:-1]) for v in re.findall(r"-?\d+\.\d+(?:e-?\d+)?f",
                                       open("src/fx/hicut_coef.inc").read().split("hicut_coef48[")[1])[25:30]]   # [5]: 1.6 kHz


def lp(x):
    y, z1, z2 = np.zeros_like(x), np.float32(0), np.float32(0)
    c0, c1, c2, c3, c4 = (np.float32(v) for v in hk)
    for k, v in enumerate(x):
        y[k] = c0 * v + z1
        z1, z2 = c1 * v - c3 * y[k] + z2, c2 * v - c4 * y[k]
    return y


want = np.concatenate([lp(w0[:n0].astype(np.float32)), lp(w0[n0:].astype(np.float32))])
err = float(np.max(np.abs(res["hc"][2] - want))) if res["hc"][2].size == w0.size else 1.0
check(f"Hi Cut 1.6 kHz (as DLY OUT's): FX 3's wet through hicut_coef48's 1.6 kHz biquad at 48 kHz, from rest, no fade-in "
      f"(largest error {err:.2e}); the same again on a restart, bit for bit",
      err < 1e-5 * max(1e-9, float(np.max(np.abs(w0)))) and not np.array_equal(res["hc"][2], res["out1"][2]) and
      np.array_equal(res["hc"][2], res["hc2"][2]) and res["hc"][0] == d1, err)
check("Hi Cut Off written out = a preset without it: FX 3's wet bit for bit, into the same bus",
      res["hcoff"][0] == d1 and np.array_equal(res["hcoff"][2], res["out1"][2]))

# MIDI CC on the knobs: a CC slot on Gain (amount 25 %, CC 20 on channel 1 at 0.5 of its 0..1 copy) plays Gain
# clamp(0 + 36 dB x 0.25 x 0.5) = 4.5 dB, bit for bit as Gain set to 4.5 dB
def with_mod(xx, p3, mods):
    return with_fx(xx, p3).replace(f"<params {p3}/>", f"<params {p3}/>" + "".join(
        f'\n            <modsource dest="{d}" src="midicc" mchan="0" ccnum="{c}" slot="0" amount="{a}"/>' for d, c, a in mods))


G3 = 'fx3bits="16" fx3crush="0" fx3drive="0" fx3gain="{}" fx34s1="1000"'
load(s, with_mod(xc, G3.format(0), [("fx3gain", 20, 250)]))
sl = e.r32(R3 + 0x10) & 0xFFFFFFFF
slots = [struct.unpack("<iHH", bytes(s.uc.mem_read(sl + 12 * i, 8))) for i in range(e.r16(R3 + 0x14))] if sl else []
check("a <modsource> on fx3gain lands in row 3's mod slots (CC 20, channel 1, amount 250)", slots == [(250, 0x8014, 0x169)],
      slots)
mod = measure(with_mod(xc, G3.format(0), [("fx3gain", 20, 250)]), 0.5)[2]
mod0 = measure(with_mod(xc, G3.format(0), [("fx3gain", 20, 250)]), 0.0)[2]
ref, ref0 = measure(with_fx(xc, G3.format(4500)), 0.0)[2], measure(with_fx(xc, G3.format(0)), 0.0)[2]
check("CC 20 at 0.5: FX 3 plays Gain 4.5 dB, bit for bit; CC 20 at 0: Gain 0 dB, bit for bit",
      ref.size and np.array_equal(mod, ref) and np.array_equal(mod0, ref0) and not np.array_equal(ref, ref0))
top = measure(with_mod(xc, G3.format(0), [("fx3gain", 20, 1000)]), 1.0)[2]
check("... the sum stops at the knob's end (amount 100 %, CC at 1: Gain +12 dB, not +36)",
      np.array_equal(top, measure(with_fx(xc, G3.format(12000)), 0.0)[2]))

# FX3 to Out 2, FX4 to Out 1: each effect's wet into its own bus (one mix each), FX3's the same as on its own
load(s, with_fx(xc, N3 + ' fxoutdest="1"', 'fx34s1="1000"'))
calls.clear()
play(s, 4)
check("FX 3 to Out 2 and FX 4 to Out 1: FX 3's wet alone into Out 2's bus (as with FX 4 off), FX 4's into Out 1's",
      calls and calls[0][0] == d2 and np.array_equal(calls[0][2], res["o2"][2]) and any(c[0] == d1 for c in calls[1:]),
      [hex(c[0]) for c in calls])

# a restart of FX 3 (idle in between) starts the OUT page from rest: its Low Cut's state (both sides) and its Level's
# gain are not taken from the last run, whatever they were left at
measure(with_fx(xc, N3 + ' fxoutlowcut="8"'))
mem = bytes(s.uc.mem_read(J3, 0x8000))
one, cuts = struct.pack("<f", 1.0), struct.pack("<ii", 8, 0)   # og[0] at 0 dB, og[1], then ocut[0] 600 Hz, ocut[1] Off
at = [k for k in range(0, len(mem) - 16, 4) if mem[k:k + 4] == one and mem[k + 8:k + 16] == cuts]
again = np.zeros(0)
if len(at) == 1:
    load(s, with_fx(xc, N3 + ' fxoutlowcut="8"'))
    s.uc.mem_write(J3 + at[0], struct.pack("<f", 4.0))                  # og[0]: a gain left from an earlier Level
    s.uc.mem_write(J3 + at[0] + 16, struct.pack("<4f", 0.5, 0.5, 0.5, 0.5))   # oz[0]: L z1, z2, R z1, z2
    calls.clear()
    play(s, 4)
    again = calls[0][2] if calls else again
check("FX 3 restarted with its OUT state left non-zero (Low Cut L / R, Level 12 dB): the same wet as from rest, bit for bit",
      again.size and np.array_equal(again, res["cut"][2]), len(at))

# a slot that is not a MIDI CC (an LFO's) on Gain: not read as a CC, even with the CC its source bits would name moved
load(s, with_mod(xc, G3.format(0), [("fx3gain", 20, 1000)]).replace('src="midicc" mchan="0" ccnum="20"', 'src="lfo1"'))
sl = e.r32(R3 + 0x10) & 0xFFFFFFFF
lslots = [struct.unpack("<iHH", bytes(s.uc.mem_read(sl + 12 * i, 8))) for i in range(e.r16(R3 + 0x14))] if sl else []
if len(lslots) == 1 and not lslots[0][1] & 0x8000:
    src = lslots[0][1]
    t = e.r32((e.r32(0x240445D0) & 0xFFFFFFFF) + 0x2B4 + ((src >> 7) & 15) * 4) & 0xFFFFFFFF
    if t and (src & 0x7F) <= 0x77:
        s.uc.mem_write(t + (src & 0x7F) * 8 + 4, struct.pack("<f", 1.0))
calls.clear()
play(s, 4)
lw = calls[0][2] if calls else np.zeros(0)
check(f"an LFO slot on fx3gain ({[(a, hex(b), hex(c)) for a, b, c in lslots]}): Gain stays 0 dB, bit for bit",
      len(lslots) == 1 and not lslots[0][1] & 0x8000 and lw.size and np.array_equal(lw, ref0))

# stock 3.1.9: an LFO slot on the Delay's Feedback / the Reverb's Decay loads (src 4) but the engine never adds it to
# their sums (FUN_0806fcd4, a sum's "slot k = source, amount"); a CC slot it does. So FX 3 / FX 4 follow CC only, as they
def fx_sum_srcs(src):
    sl_ = '<modsource dest="{}" src="midicc" mchan="0" ccnum="21" slot="0" amount="500"/>' if src == "cc" else \
          '<modsource dest="{}" src="lfo1" slot="0" amount="500"/>'
    xx = x
    for r_, d_ in ((0, "feedback"), (1, "decay")):
        mm = re.search(rf'<cell row="{r_}" layer="3" type="[a-z]+">\n( *)<params [^\n]*/>\n', xx)
        xx = xx.replace(mm.group(0), mm.group(0) + mm.group(1) + sl_.format(d_) + "\n")
    got = []
    h = s.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, u: got.append((uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_LR) & ~1)),
                      begin=0x0806FCD4, end=0x0806FCD4)
    load(s, xx)
    play(s, 4)
    s.uc.hook_del(h)
    return sorted({lr for p_, lr in got if p_ and lr in (0x080544F0, 0x0804E87C)})


fx_cc, fx_lfo = fx_sum_srcs("cc"), fx_sum_srcs("lfo")
check(f"stock: a CC slot on the Delay's Feedback / the Reverb's Decay reaches their sums ({[hex(v) for v in fx_cc]}); an "
      f"LFO 1 slot never does ({fx_lfo}): FX 3 / FX 4 take CC slots only, as the Delay / Reverb",
      fx_cc == [0x0804E87C, 0x080544F0] and fx_lfo == [])

# a CC-moved knob lands on the nearest step: Bits 4 + 15 x 10 % x 0.4 = 4.6 plays Bits 5 (not 4)
B3 = 'fx3bits="{}" fx3crush="0" fx3drive="0" fx3gain="0" fx34s1="1000"'
b46 = measure(with_mod(xc, B3.format(4), [("fx3bits", 20, 100)]), 0.4)[2]
b5, b4 = measure(with_fx(xc, B3.format(5)), 0.0)[2], measure(with_fx(xc, B3.format(4)), 0.0)[2]
check("CC 20 at 0.4 on Bits 4 (amount 10 %): 4.6 rounds to Bits 5, bit for bit",
      b46.size and np.array_equal(b46, b5) and not np.array_equal(b5, b4))


# a Level change while FX 3 runs ramps across the block from the gain it ended the last block at (no step)
def two_blocks(poke):
    load(s, with_fx(x, N3))
    calls.clear()
    for q in range(4):
        s.pad_msg(0x42, 0, q, 60, 100)
    for k in range(2):
        if k == 1 and poke:
            s.uc.mem_write(J3 + at[0], struct.pack("<f", 2.0))   # og[0]: the last block ended at +6 dB
        assert s.audio_block(), s.b.crashes
    return [c[2].astype(np.float64) for c in calls]


ok = False
if len(at) == 1:
    rb, pb = two_blocks(False), two_blocks(True)
    if len(rb) >= 2 and len(pb) >= 2 and rb[1].size == pb[1].size and np.any(rb[1]):
        nn = rb[1].size // 2
        ramp = np.tile(2.0 - np.arange(1, nn + 1) / nn, 2)
        ok = np.array_equal(pb[0], rb[0]) and np.allclose(pb[1], rb[1] * ramp, rtol=1e-5, atol=1e-9 * np.max(np.abs(rb[1])))
check("Level: a block after a gain change ramps from the old gain (2.0) to the new (1.0) across the block", ok)

# ---- 2.6: the sends' gains from one walk of each FX store (fx34.c sends), not sixteen get() walks ----
# The same mask and g[2][16] as get()'s first-entry-per-id over random stores (duplicate ids, other ids between, every
# value range, empty, missing ids, count > cap, no entry list), as 2.6 gave before (SENDS_DIGEST, this script on the repo
# before the change); and fx34_frame (the GUI's every frame) under its ceiling with the project's own rows 3 / 4.
from unicorn import UC_HOOK_CODE

SENDS_DIGEST = "1f5fd8e100a130c3"
FRAME_BASE, FRAME_MAX = 3_403, 2_000   # after the change: 1,478
jb = s.call(e.sym["j3_block"])[1] & 0xFFFFFFFF
J3O = {}
for k, v in re.findall(r"#define (J3_\w+) (\([^)]*\)|\S+)", open("src/core/j3.h").read()):
    J3O[k] = eval(re.sub(r"\b(0x[0-9a-fA-F]+|\d+)u\b", r"\1", v), {}, J3O)
F34 = jb + J3O["J3_FX34"]                                   # struct fx34: magic, mask, g[2][16]
ST3 = APP + 0x2FC0 + 3 * 0x18
ncnt = [0]
hc = s.uc.hook_add(UC_HOOK_CODE, lambda *_: ncnt.__setitem__(0, ncnt[0] + 1))
fcost = []
for _ in range(3):
    ncnt[0] = 0
    s.call(e.sym["fx34_frame"])
    fcost.append(ncnt[0])
s.uc.hook_del(hc)
print(f"     fx34_frame with the project's rows 3 / 4: {fcost} instructions (2.6 before: {FRAME_BASE:,})")
check(f"fx34_frame (every GUI frame) costs at most {FRAME_MAX:,} with the project's rows 3 / 4 (2.6 before: "
      f"{FRAME_BASE:,})", max(fcost) <= FRAME_MAX, fcost)
saved = [bytes(s.uc.mem_read(ST3 + 0x18 * k, 0x10)) for k in (0, 1)]
rng = __import__("random").Random(2026)
OTHER = [0x166, 0x167, 0x168, 0x169, 0x16A, 0x16B, 0x16C, 0x16D, 0x148, 0x149, 0x14A, 0x14B, 0x14F, 0x15C, 0x176,
         0x17B, 0x0, 0xFFFF, 0x350, 0x377]
EDGEV = [0, 1, -1, 999, 1000, 1001, 1099, 2000, -1000, 0x7FFFFFFF, -0x80000000]


def rand_store():
    kind = rng.randrange(8)
    if kind == 0:                                              # count > cap: get() reads nothing
        return [(rng.choice(SEND), rng.randrange(1, 1000)) for _ in range(5)], 3, True
    if kind == 1:                                              # no entry list
        return [], 8, False
    m = rng.randrange(1, 48)
    ent = []
    for _ in range(m):
        r = rng.random()
        pid = rng.choice(SEND) if r < 0.6 else rng.choice(OTHER) if r < 0.9 else rng.randrange(0x10000)
        val = rng.choice(EDGEV) if rng.random() < 0.3 else rng.randrange(-300, 1300)
        ent.append((pid, val))
    if kind == 2:                                              # every send once, then their duplicates
        ent = [(p, rng.randrange(0, 1001)) for p in SEND] + ent
    return ent, max(len(ent), 1) + rng.randrange(3), True


hs, ncase = __import__("hashlib").sha256(), 0
s.uc.mem_map(SCRATCH + 0x2000, 0x1000)                     # the random stores' entry lists (fwrig maps SCRATCH's first 4 KB)
for case in range(160):
    for k in (0, 1):
        ent, cap, has = rand_store()
        buf = SCRATCH + 0x2000 + 0x400 * k
        s.uc.mem_write(buf, b"".join(struct.pack("<HHi", p, 0xA5A5, v) for p, v in ent))
        st = ST3 + 0x18 * k
        s.uc.mem_write(st + 4, struct.pack("<I", buf if has else 0))
        s.uc.mem_write(st + 0xA, struct.pack("<HH", len(ent) if has else 3, cap))
    s.call(e.sym["fx34_frame"])
    hs.update(bytes(s.uc.mem_read(F34 + 4, 4 + 4 * 32)))
    ncase += 1
for k in (0, 1):
    s.uc.mem_write(ST3 + 0x18 * k, saved[k])
s.call(e.sym["fx34_frame"])
dg = hs.hexdigest()[:16]
print(f"     sends: {ncase} store pairs, digest {dg}")
check(f"{ncase} random store pairs: the mask and the 32 gains as 2.6's sixteen get() walks gave (SENDS_DIGEST)",
      dg == SENDS_DIGEST, dg)
print(f"{fails} failed")
sys.exit(1 if fails else 0)
