"""FX3 (crusher) and FX4 (flanger): the DSP on the Mac, the firmware's storage, audio routing and page in emulation.

DSP (src/crusher.c, src/flanger.c built here with clang, as they are in bank 2):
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
import ctypes
import os
import re
import struct
import subprocess
import sys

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
subprocess.run(["clang", "-O2", "-shared", "-fPIC", "-Wno-unknown-pragmas", "-o", LIB, "src/crusher.c", "src/flanger.c"],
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
src = open("src/fl_tables.inc").read()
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


def play(s, blocks=40):
    for q in range(4):
        s.pad_msg(0x42, 0, q, 60, 100)
    out = []
    for k in range(blocks):
        assert s.audio_block(), s.b.crashes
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
check("after the boot: rows 3 / 4 hold the four knobs first, then the sixteen sends, all at their defaults",
      d3 == KNOBS3 + [(p, 0) for p in SEND] and d4 == KNOBS4 + [(p, 0) for p in SEND], (d3[:5], d4[:5]))
load(s, x)
quiet_b2 = play(s)
x2 = with_fx(x, 'fx3bits="4" fx3crush="900" fx34s1="800" fx34s16="1000"', 'fx4rate="60" fx34s2="700"')
load(s, x2)
d3, d4 = dict(entries(s, R3)), dict(entries(s, R4))
check("a preset's values land in rows 3 / 4 (Bits 4, Crush 90 %, FX 3 sends 1 / 16, Rate step 60, FX 4 send 2)",
      (d3[0x166], d3[0x167], d3[0x150], d3[0x17A], d4[0x16A], d4[0x151], d4[0x150]) == (4, 900, 800, 1000, 60, 700, 0),
      (d3, d4))
ran, one, saved = s.save_project()
y = saved.decode()
m3 = re.search(r'<cell row="3" layer="3" type="null">\s*<params ([^/]*)/>', y)
m4 = re.search(r'<cell row="4" layer="3" type="null">\s*<params ([^/]*)/>', y)
check("... and are written back (savexml) in rows 3 / 4's <params>",
      bool(m3 and m4) and 'fx3bits="4"' in m3.group(1) and 'fx34s1="800"' in m3.group(1) and 'fx4rate="60"' in m4.group(1)
      and 'fx34s2="700"' in m4.group(1), (m3 and m3.group(1)[:200], m4 and m4.group(1)[:200]))
load(s, x)
check("a preset without them (stock 3.1.9's rows 3 / 4: type=\"null\", empty <params>) gives the defaults",
      entries(s, R3) == KNOBS3 + [(p, 0) for p in SEND] and entries(s, R4) == KNOBS4 + [(p, 0) for p in SEND])

# audio: the wet goes in with sends on, and goes away again
outs = {}
for name, p3, p4 in (("FX3", 'fx3bits="6" fx3crush="600" fx3drive="300" fx34s1="1000" fx34s2="1000"', ""),
                     ("FX4", "", 'fx4feedback="900" fx34s1="1000" fx34s3="1000"'),
                     ("both", 'fx34s1="1000" fx34s4="1000"', 'fx34s1="1000" fx34s4="1000"')):
    load(s, with_fx(x, p3, p4))
    outs[name] = play(s)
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
run_tail = bytes(s.uc.mem_read(j3 + 0xB30 + 166, 4))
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
print(f"{fails} failed")
sys.exit(1 if fails else 0)
