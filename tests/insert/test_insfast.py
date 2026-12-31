"""The per-pad inserts' inner loops (2.5, insert_dsp.c ph_run / fl_run, transient.c ts_run) under Unicorn,
through insert_run_a as the pad process enters it, on the image this tree links.
 The Phaser's stage memories and coefficients are held in registers for a block (one inlined loop per model), the
 Flanger's wet low-pass / Tape choices and the Transient's Smooth / stereo choices are made once a block instead of
 every sample. Same operations in the same order: every block's output is pinned to the base image's (CYBERBOX 2.4 +
 the peak fixes): every type and model (Phaser x5, Flanger x4, Gate, Transnt x3), eight knob sets each (all at 0, all
 at 100 %, then mixes of 0 / 100 % / random), a knob move halfway (the smoothing), stereo and mono, 128- and
 100-frame blocks, 14 blocks a run: 5,824 blocks. sha256 of each block's output, first 16 hex digits, joined per
 run, all runs sha256'd again.
 Cost: instructions for one steady 128-frame stereo block (knob set 3), against ceilings the base image is over.
NOT run: the chip (cycles, SDRAM waits): instructions only."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib, json, os, struct
import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import *
from emu import RET, STACK, Emu
IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
e.uc.mem_map(0x38800000, 0x1000); e.uc.mem_map(0x58024000, 0x1000); e.uc.mem_map(0xC0000000, 0x90000)
BLOCK, BANK = 0xC0000000, 0xC0000000 + 0x56800 + 0xB000
PMEM, PCHECK = 0x38800F70, 0x38800F74
APP = 0x24020088; APP_PADS = APP + 0x1840
ARR, PAD, BUF, L, R = 0x24072000, 0x24068000, 0x24069000, 0x2406A000, 0x2406B000
IDS = {"ins": 0x1B6, "ph": 0x1B7, "fl": 0x1B8, "rate": 0x1B9, "depth": 0x1BA, "manual": 0x1BB, "fb": 0x1BC,
       "spread": 0x1BD, "mix": 0x1BE, "thresh": 0x1C2, "attack": 0x1C3, "hold": 0x1C4, "release": 0x1C5, "floor": 0x1C6,
       "trmodel": 0x170, "tratt": 0x171, "trsus": 0x172, "trspeed": 0x173, "trlen": 0x174, "trout": 0x175, "trmix": 0x176}
e.w32(PMEM, BLOCK); e.w32(PCHECK, BLOCK ^ 0x5052534D)
e.uc.mem_write(0x2405FFD0, struct.pack("<I", 0x43505534)); e.uc.mem_write(0x2405FFD0 + 35, b"\x01")
def store(q, **kw):
    vals = {0x4: 500, 0xDB: 0}; vals.update({IDS[k]: v for k, v in kw.items()})
    rows = sorted(vals.items()); at = ARR + q * 0x100
    e.uc.mem_write(at, b"".join(struct.pack("<HHi", i, 0, v) for i, v in rows))
    s = APP_PADS + (q // 4) * 0xF0 + (q % 4) * 0x30
    e.w32(s + 4, at); e.uc.mem_write(s + 10, struct.pack("<H", len(rows)))
def scan():
    for _ in range(16): e.call("insert_tick")
def run(q, l, r, count=None):
    e.uc.mem_write(PAD, bytes(0xC00)); e.w32(PAD + 0x18, (q % 4) | (q // 4) << 8)
    n = len(l)
    e.uc.mem_write(L, l.tobytes())
    if r is not None: e.uc.mem_write(R, r.tobytes())
    e.uc.mem_write(BUF, struct.pack("<IIIIBB", n, n, L, R if r is not None else 0, 0, 1 if r is not None else 0))
    sp = STACK - 0x100; e.w32(sp + 0x18, BUF); e.w32(sp + 0x1C, 1)
    e.uc.reg_write(UC_ARM_REG_R4, PAD); e.uc.reg_write(UC_ARM_REG_SP, sp); e.uc.reg_write(UC_ARM_REG_LR, RET | 1)
    e.uc.emu_start(e.sym["insert_run_a"] | 1, RET, count=50_000_000)
    assert e.uc.reg_read(UC_ARM_REG_PC) == RET
    return bytes(e.uc.mem_read(L, 4 * n)) + (bytes(e.uc.mem_read(R, 4 * n)) if r is not None else b"")
rng = np.random.default_rng(7)
def signal(n):
    t = np.arange(n)
    env = np.where((t // 700) % 3 == 2, 0.0, np.exp(-(t % 700) / 150.0))
    a = (0.9 * env * rng.uniform(-1, 1, n) + 0.3 * np.sin(t * 0.03)).astype(np.float32)
    b = (0.8 * env * rng.uniform(-1, 1, n) - 0.25 * np.sin(t * 0.011)).astype(np.float32)
    return a, b
def knobs(kind, m, i):
    r = np.random.default_rng(1000 + 97 * i + 13 * m + kind)
    pick = lambda: int(r.choice([0, 1000, int(r.integers(0, 1001))]) if i > 1 else (0 if i == 0 else 1000))
    if kind in (1, 2):
        d = dict(ins=kind, **{("ph" if kind == 1 else "fl"): m}, rate=pick(), depth=pick(), manual=pick(), fb=pick(),
                 spread=pick(), mix=pick())
    elif kind == 3:
        d = dict(ins=3, thresh=pick(), attack=pick(), hold=pick(), release=pick(), floor=pick(), mix=pick())
    else:
        d = dict(ins=4, trmodel=m, tratt=2 * pick() - 1000 if i != 2 else 0, trsus=2 * pick() - 1000 if i != 2 else 0,
                 trspeed=pick(), trlen=pick(), trout=24 * pick() - 12000, trmix=pick())
    return d
CONF = [(1, m) for m in range(5)] + [(2, m) for m in range(4)] + [(3, 0)] + [(4, m) for m in range(3)]
NSET = int(os.environ.get("NSET", "8"))
out = {"hash": {}, "cost": {}}
allh = hashlib.sha256()
q = 2
for kind, m in CONF:
    for i in range(NSET):
        for stereo in (1, 0):
            for n in (128, 100):
                e.uc.mem_write(BANK, bytes(0x22000)); store(q, **knobs(kind, m, i)); scan()
                a, b = signal(n * 14)
                hs = []
                for k in range(14):
                    if k == 7:
                        store(q, **knobs(kind, m, i + 50)); scan()       # a knob move mid-run: the smoothing
                    o = run(q, a[k*n:(k+1)*n], b[k*n:(k+1)*n] if stereo else None)
                    hs.append(hashlib.sha256(o).hexdigest()[:16])
                key = f"{kind}.{m}.{i}.{'st' if stereo else 'mo'}.{n}"
                out["hash"][key] = hs; allh.update("".join(hs).encode())
# cost: steady state, settings 3, stereo, 128 frames
cnt = {"n": 0}
for kind, m in CONF:
    e.uc.mem_write(BANK, bytes(0x22000)); store(q, **knobs(kind, m, 3)); scan()
    a, b = signal(128 * 4)
    for k in range(3): run(q, a[k*128:(k+1)*128], b[k*128:(k+1)*128])
    h = e.uc.hook_add(UC_HOOK_CODE, lambda uc, ad, s, u: cnt.__setitem__("n", cnt["n"] + 1))
    cnt["n"] = 0; run(q, a[384:512], b[384:512]); e.uc.hook_del(h)
    out["cost"][f"{kind}.{m}"] = cnt["n"]
out["all"] = allh.hexdigest()[:16]
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


BASE_ALL = "58b8429428be6228"            # the base image's outputs, every run above
check(f"every insert type, model and knob set: {sum(len(v) for v in out['hash'].values()):,} blocks, the same output as "
      f"the base image ({out['all']})", out["all"] == BASE_ALL, out["all"])
# instructions a steady 128-frame stereo block: base 20,850 / 24,217 / 25,841 / 45,452 / 27,009 (Phaser),
# 12,621 / 12,651 / 13,837 / 12,846 (Flanger), 5,760 (Gate), 7,821 / 7,875 / 8,006 (Transnt)
CEIL = {"1.0": 11000, "1.1": 14500, "1.2": 12500, "1.3": 20000, "1.4": 13000, "2.0": 12400, "2.1": 12400,
        "2.2": 12300, "2.3": 11800, "3.0": 5800, "4.0": 6400, "4.1": 6400, "4.2": 6400}
NAME = {"1.0": "Pebble", "1.1": "Ninety", "1.2": "Vibe", "1.3": "Deep", "1.4": "Steps", "2.0": "Electra", "2.1": "Jet",
        "2.2": "Tape", "2.3": "Metal", "3.0": "Gate", "4.0": "Differ", "4.1": "Punch", "4.2": "Smooth"}
print("     instructions per 128-frame stereo block: " + ", ".join(f"{NAME[k]} {v:,}" for k, v in out["cost"].items()))
for k, c in CEIL.items():
    check(f"{NAME[k]}: {out['cost'][k]:,} instructions a block, under {c:,} ({out['cost'][k] / 128:.0f} a stereo frame)",
          out["cost"][k] < c, out["cost"][k])
print(f"{fails} failure(s)")
sys.exit(1 if fails else 0)
