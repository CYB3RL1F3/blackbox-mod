"""Granular pads, CPU only (CYBERBOX 2.5, 2.8: src/grain/gran_thunk.S, src/grain/gran_b2.c), on the patched image.
 1 gran_grain (2.8): the granular voice's one call of stock's grain renderer FUN_08057db8 (@0x08058086) goes to bank 2's
   gran_grain_b2, which does the whole function: both channels' resampling in one pass and the mix without a division a
   frame. (Until 2.7 the hook, gran_rs, stood inside that function, on the first of its two resampler calls @0x08057f78.)
 (FUN_0805f614's +0.0 fill, every pad type and the mixer, is patches/cpu.py BUS's in 2.5, in stock's own bytes:
 test_busfast.py holds it against stock's.)
It changes no sample. It is held against stock's own code in the same emulator (stock's call bytes written back, or bank 2
made to read as absent; tools/diff_gran.py) on random grains and on given ones at every limit of what the fast loops take;
wrong versions of gran_b2.c, one for each of those limits, must be caught by the same grains. Then granular projects are
rendered and every block's output is pinned to the base image's (CYBERBOX 2.4 + the peak fixes), and their cost must be
under what the base spends."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import random
import re
import subprocess
import time

sys.path.insert(0, "tools")
import diff_gran as D
import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from findbl import decode_bl
from unicorn import UC_HOOK_BLOCK, UC_HOOK_MEM_READ

fails = 0
T0 = time.time()


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


# The base image's outputs for the two granular projects below (sha256 of the blocks' outputs, first 16 hex digits)
BASE_G = {"g2x4": "57b6b34554502799", "g3": "98f3aca61eee5248"}
# ... and its audio-task instructions in them (block 0, and all blocks), for the ceilings
BASE_I = {"g2x4": (470_332, 9_313_097), "g3": (359_464, 8_433_213)}

img = open(fwrig.IMAGE, "rb").read()
stock = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
at = lambda a, n, b=img: b[a - 0x08040000:a - 0x08040000 + n]
STOCK_FILL = bytes.fromhex("9fed010a")        # vldr s0, [pc, #4] @0x0805f614
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
rig = D.Rig(fwrig.IMAGE)
sym = rig.sym
HAVE = all(k in sym for k in ("gran_grain", "gran_grain_b2"))
check("the patched image: the granular voice's call of the grain renderer (0x08058086) goes to gran_grain, in the cave, its "
      "bank 2 half in bank 2", at(D.CALL, 4, stock) == D.STOCK_CALL and at(D.CALL, 4) != D.STOCK_CALL
      and HAVE and 0x080F1E78 <= sym["gran_grain"] < 0x08100000 and 0x08100000 <= sym["gran_grain_b2"] < 0x081C0000)


def decode(a):
    i = next(md.disasm(at(a, 4), a))
    return i.mnemonic, i.op_str


check("... a bl; the fill stub's first word (0x0805f614) and its 0.0 (0x0805f61c) stock's, its tail BUS's b.w",
      HAVE and decode(D.CALL) == ("bl", f"#{sym['gran_grain'] & ~1:#x}") and at(0x0805F614, 4) == STOCK_FILL
      and at(0x0805F61C, 4) == bytes(4), (decode(D.CALL), decode(0x0805F614), decode(0x0805F618)))
callers = [a for a in range(0x08040000, 0x08040000 + len(stock) - 4, 2)
           if (r := decode_bl(a)) and r[0] & ~1 == D.STOCK_FN]
check("... stock's renderer (0x08057db8-0x08057fdf) and its resampler (0x080603ec-0x0806048f) are untouched (what runs "
      "without bank 2), and nothing else calls the renderer but itself (0x08057fd2)",
      at(0x08057DB8, 0x228) == at(0x08057DB8, 0x228, stock) and at(0x080603EC, 0xA4) == at(0x080603EC, 0xA4, stock)
      and callers == [0x08057FD2, D.CALL], [hex(a) for a in callers])
if not HAVE:
    print("  (no gran_grain in this build: the kernel checks are skipped)")
    fails += 6

if HAVE:
    # ---- the renderer against stock's, on tools/diff_gran.py's grains
    ALL = D.edges()
    kinds = {}
    for c in ALL:
        k = c["what"]["layout"].split()[0]
        kinds[k] = kinds.get(k, 0) + 1
    bad, cov, deep = D.compare(rig, ALL)
    check(f"1: {len(ALL)} given grains {kinds}: windows of 1 frame to past the 261,888 the fast mix takes (261,887 / 888 / 889 "
          "and the first places where the arithmetic would fail), rates 0, negative, denormal, 65,536, infinite and NaN with "
          "phases to match, reads cut to under 4 samples, outputs on what is read or on each other: both outputs, all "
          "buffers, the grain, the engine, the calls of the reader and the restart, the stack and callee-saved registers "
          "bit for bit stock's, with bank 2 and without it "
          f"({cov.get('stock faults', 0)} of them left out: stock itself faults there)", not bad and cov.get("stock faults", 0) <= 22, bad[:4])
    bad, cov2, deep2 = D.compare(rig, D.rand(3000, 2028))
    check(f"... and 3,000 random grains (-24..+24 semitones, 0 to 2,000 frames, mono, NaN / denormal samples, grains ending "
          f"in the block: {cov2})", not bad and cov2.get("stock faults", 0) == 0, bad[:4])
    check(f"... each of bank 2's loops and its two fallbacks ran in them ({rig.paths}) and stock's reader and restart are "
          f"called no deeper in the stack than stock's own ({max(deep[1], deep2[1])} bytes, stock {max(deep[0], deep2[0])})",
          min(rig.paths.values()) >= 100 and deep[1] <= deep[0] and deep2[1] <= deep2[0], (rig.paths, deep, deep2))

    # the same grains against wrong versions: gran_b2.c changed in one place, built with build.sh's flags, put behind the
    # same hook. (Not here because they are no errors: the first place rounded down instead of up, and a NaN rate let into
    # the fast loop - both proved the same.)
    SRC = open("src/grain/gran_b2.c").read()
    rnd = list(D.rand(60, 2029))
    WRONG = [
        ("the step rounded down", "((y - sh * len) << 14) + len - 1;", "((y - sh * len) << 14);"),
        ("the window limit raised to 262,144", "len - 1u < 0x3FF00u", "len - 1u < 0x40000u"),
        ("the frame limit raised", "(uint32_t)n < 0x400u", "(uint32_t)n < 0x1000u"),
        ("the place limit raised", "w < 0x20000u", "w < 0x80000u"),
        ("a gain register swapped in the mix", '"vfma.f32 s15, s13, s0\\n"', '"vfma.f32 s15, s13, s1\\n"'),
        ("a channel's register swapped in the resampler", '"vmul.f32 s14, s7, s1\\n"', '"vmul.f32 s14, s3, s1\\n"'),
        ("an infinite rate let in", "r < 65536.0f", "r <= __builtin_inff()"),
        ("a huge rate let in", "r < 65536.0f", "r < 1e30f"),
        ("a negative phase let in", "ph >= 0.0f &&", ""),
        ("the resampler's end one later", "need - 4, n, &at", "need - 3, n, &at"),
        ("the samples it may read counted 4 short", "(need > 0 ? need : 0) + 4", "(need > 0 ? need : 0)"),
        ("the short way's limit raised to 262,144 (2.12)", "#define USUAL 0x3FC00u", "#define USUAL 0x40000u"),
        ("the depth limit lowered", "d > 1", "d > 0"),
        ("the place moved on by the whole block", "g->wpos = (int)w + n;", "g->wpos = (int)w + total;")]
    for a in re.findall(r"apart\([^()]*\)", SRC[SRC.index("void gran_grain_b2"):]):      # each overlap it looks for
        WRONG.append((f"without {a}", a, "1"))
    missed = []
    for name, a, b in [("nothing changed", "", "")] + WRONG:
        assert not a or a in SRC, f"gran_b2.c no longer has: {a}"
        rig.swap(rig.load(SRC.replace(a, b) if a else SRC))
        if bool(D.compare(rig, ALL + rnd, ("new",), 1)[0]) != bool(a):
            missed.append(name)
    rig.swap(None)
    check(f"... {len(WRONG)} wrong versions of gran_b2.c are each caught by them, and gran_b2.c rebuilt as it is passes",
          len(WRONG) == 24 and not missed, missed)
    r = subprocess.run([sys.executable, "-B", "tools/gen_gran.py", "--check", "src/grain/gran_b2.c"], capture_output=True, text=True)
    check("... its loops' bodies are tools/gen_gran.py's", r.returncode == 0, r.stdout[-300:] + r.stderr[-300:])

    # cost: the calls 2.5's gran_rs was measured on (the resampler's stage), and the whole function
    R = random.Random(2025)
    pool = D.Cases(2025).pool[0]
    cost = {"resample": [0, 0, 0], "all": [0, 0, 0]}
    rig.meter(True)
    for k in range(160):
        st = R.uniform(-24, 24) if k % 5 else R.choice((-24, -12, -7, 0.01, 7, 12, 19, 24))
        n = R.choice((0, 1, 2, 3, 7, 64, 127, 128, 200, 256)) if k % 3 == 0 else R.randrange(1, 257)
        need = int(n * 2 ** (st / 12)) + 8
        c = D.case(pool, n=n, rate=2 ** (st / 12), phase=R.random(),
                   room=R.choice((need, max(0, need // 2), R.randrange(0, need + 1), 3, 4, 5)))
        for i, m in enumerate(("stock", "new", "off")):
            rig.run(c, m)
            cost["resample"][i] += rig.count["resample"]
            cost["all"][i] += sum(rig.count.values())
    rig.meter(False)
    print(f"  (instructions over 160 grains, stock / bank 2 / without: the resampler's stage {cost['resample']}, all {cost['all']})")
    check("... with bank 2 at most 85% of stock's instructions, the resampler alone and the whole function; without it at most "
          "1% more (the gate)", all(b <= 0.85 * a and c <= 1.01 * a for a, b, c in cost.values()), cost)

# ---- granular projects, whole firmware: every block's output against the base image's
GP = dict(graincount=8, grainsize=500, graindensity=500, grainscat=300, grainreadspeed=1000, grainpanrnd=500,
          grainsizeperc=500)


def scenario(name, pads, nb, refire):
    """pads: [(grain overrides, polymode, notes)]; notes again 12 up at `refire`. -> the granular pads, per block
    (instructions, SDRAM reads, digest), all blocks' digest and instructions, one more step ran and nothing crashed"""
    s = fwrig.Sim(fwrig.IMAGE, True, {f"g{k}.wav": fwrig.wav16(48000 * 20, seed=k + 3) for k in range(3)})
    e, uc = s.e, s.uc
    x = s.save_project()[2].decode()
    for c, (over, poly, _n) in enumerate(pads):
        m = re.search(rf'<cell row="1" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        g = dict(GP, **over)
        prm = re.sub(r'\bcellmode="[^"]*"', 'cellmode="3"', m.group(2))
        prm = re.sub(r'\bpolymode="[^"]*"', f'polymode="{poly}"', prm)
        for k, v in (("fx1send", 600), ("fx2send", 500)):
            prm = re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
        extra = "".join(f'{k}="{v}" ' for k, v in g.items())
        x = x.replace(m.group(0), f'<cell row="1" column="{c}" layer="0" filename="\\\\Kit\\\\g{c}.wav" type="sample">\n'
                                  f'{m.group(1)}<params {extra}{prm}/>\n')
    s.settle(5)
    assert s.request_load(x.encode())[0]
    for _ in range(80):
        assert s.step(gui=True), s.b.crashes
    y = s.save_project()[2].decode()
    got = re.findall(r'<cell row="1" column="\d"[^\n]*type="sample">\n *<params [^\n]*cellmode="3"', y)
    info = {}
    cnt = [0, 0]

    def onb(u, a, sz, _):
        if s.b.stage == "audio":
            k = info.get((a, sz))
            if k is None:
                k = info[(a, sz)] = len(list(md.disasm_lite(bytes(u.mem_read(a, sz)), a))) or 1
            cnt[0] += k

    def onr(u, acc, a, size, v, _):
        if s.b.stage == "audio":
            cnt[1] += 1
    uc.hook_add(UC_HOOK_BLOCK, onb)
    uc.hook_add(UC_HOOK_MEM_READ, onr, begin=0xC0000000, end=0xC3FFFFFF)
    uc.ctl_flush_tb()

    def fire(off):
        for c, (_o, _p, notes) in enumerate(pads):
            for nt in notes:
                s.pad_msg(0x42, 1, c, nt + off, 100)
    fire(0)
    res = []
    for b in range(nb):
        if b == refire:
            fire(12)
        cnt[0] = cnt[1] = 0
        assert s.audio_block(), s.b.crashes
        res.append((cnt[0], cnt[1], hashlib.sha256(s.out()).hexdigest()[:16]))
        assert s.disk_step()
        if b % 4 == 0:
            assert s.gui_frame()
    dg = hashlib.sha256("".join(r[2] for r in res).encode()).hexdigest()[:16]
    tot = sum(r[0] for r in res)
    print(f"  ({name}: {len(got)} granular pads; block 0 {res[0][0]:,} instructions, {res[0][1]:,} SDRAM reads; "
          f"{nb} blocks {tot:,} / {sum(r[1] for r in res):,}; digest {dg} [{time.time() - T0:.0f}s])", flush=True)
    return len(got), res, dg, tot, s.step(gui=True) and not s.b.crashes


# 2 pads x 4 notes, pitched (the profile's heavy case), Poly; notes again 12 up at block 24 (+12 and more: the fetch
# cut short)
n, r, dg, tot, runs = scenario("g2x4", [({}, 2, (48, 52, 55, 59)), (dict(grainreadspeed=1700, grainscat=800), 2, (62, 65, 69, 72))],
                         40, 24)
check("3: two granular pads x 4 notes (pitched, read speed 1.0 and 1.7), again 12 up at block 24: 40 blocks, each the "
      "base image's output", n == 2 and dg == BASE_G["g2x4"], (n, dg))
check(f"... block 0 {r[0][0]:,} instructions (base {BASE_I['g2x4'][0]:,}), at most 92% of it; all 40 at most 92%",
      r[0][0] <= 0.92 * BASE_I["g2x4"][0] and tot <= 0.92 * BASE_I["g2x4"][1], (r[0][0], tot))
check("... the kernels left the machine running: one more step, no crash", runs)
# 3 pads: one at its root (rate 1.0: no resampler), small grains and wide scatter, long grains slow read; Mono
n, r, dg, tot, runs = scenario("g3", [({}, 0, (60,)), (dict(grainsize=40, grainscat=1000, graincount=16), 2, (36, 84)),
                                (dict(grainsize=1000, grainreadspeed=250), 2, (47, 73))], 32, 16)
check("4: three granular pads (root note, tiny grains, long slow grains; -24..+24 semitones): 32 blocks, each the "
      "base image's output", n == 3 and dg == BASE_G["g3"], (n, dg))
check(f"... all 32 blocks in at most 95% of the base's instructions (base {BASE_I['g3'][1]:,})",
      tot <= 0.95 * BASE_I["g3"][1], tot)
check("... the kernels left the machine running: one more step, no crash", runs)
print(f"{'ALL PASS' if not fails else f'{fails} FAILED'} [{time.time() - T0:.0f}s]")
sys.exit(1 if fails else 0)
