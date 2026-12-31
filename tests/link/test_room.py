"""Room in bank 1 (12-22): code moved out of the cave into stock's dead code, unchanged. The proof it is the same program.

The SD installer refuses a BLACKBOX.bin over 785,651 bytes (test_imagesize.py), so every byte of the cave counts. Stock's
dead preset writer and its helpers already hold code of ours (cave.ld.in DEAD1 / DEAD2, test_deadcode.py). The rest
of FUN_0809557c, 0x080956b0..0x0809590f, was proved dead there too (only that function's own first block, which is DEAD1,
branches into it; no pointer to it anywhere) but held nothing of ours. DEAD1 now runs over it (904 -> 1,512 bytes), and
four objects moved out of the cave into the two ranges, their code unchanged: rotate.o (the piano roll's Event rotate:
rotate_knob, rotate_apply), modes_thunk.o (chop_modes_fill) and pads_thunk.o (pads_panels_thunk) into DEAD1,
seqmode_thunk.o (seqmode_cross_thunk) into DEAD2 beside nothing else of stock's. Bank 2 does not change (the same payload
and id: a unit keeps the BBEXTRA.BIN it has). No instruction is added anywhere, so no path gets slower.
Checked:
 1. the regions: DEAD1 ends at 0x08095910, where FUN_08095910 starts (src/link/cave.ld.in, patches/cave.py); the moved
    objects are linked in DEAD1 / DEAD2 and nothing of theirs is left in the cave;
 2. THE SAME PROGRAM, RELINKED: these sources are built twice in copies (out/room/): as this tree lays them out, and with
    the lists from before the move (DEAD1 = envmod seqmode, DEAD2 = meter seqlayer_thunk), which is the base layout.
    Every input section of bank 1's code (cave, DEAD1, DEAD2) is in both, the same size, and its bytes are the same but
    for branches and pointer words whose targets are the same place (the same input section and offset, or the same
    stock address); every byte of stock's part that differs (outside the two ranges) is such a branch or word too; bank
    2 is byte-identical;
 3. in emulation, the two images in lockstep from each stock call site of the moved code (bl @0x080c179a rotate_knob,
    @0x080b8a9a and @0x080a5a52 chop_modes_fill, @0x080b43a4 pads_panels_thunk, @0x0809fef6 seqmode_cross_thunk) to its
    return, with bank 2 live, with bank 2 erased, and with backup SRAM's clock and write access off: the same
    instructions (an address of ours compared as its section and offset), the same memory writes (values likewise),
    the same registers back;
 4. the room: the cave is at least 300 bytes smaller than the base layout's (printed).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import bisect
import os
import re
import shutil
import struct
import subprocess

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12,
                               UC_ARM_REG_SP)

from emu import BASE, Emu

SETS = "solo slice duck chord cond filter cpu od comp seqfix fx2 munchi master fault cave".split()
STOCK_END, CAVE_HI = 0x080F1E78, 0x08100000
DEAD1 = (0x08095328, 0x08095910)
DEAD2 = (0x08096754, 0x08096AD4)
MOVED = {"rotate": DEAD1, "modes_thunk": DEAD1, "pads_thunk": DEAD1, "seqmode_thunk": DEAD2}
SYMS = {"rotate_knob": DEAD1, "rotate_apply": DEAD1, "chop_modes_fill": DEAD1, "pads_panels_thunk": DEAD1,
        "seqmode_cross_thunk": DEAD2}
OLD_LISTS = {"DEAD1_SRCS": "envmod seqmode", "DEAD2_SRCS": "meter seqlayer_thunk"}   # before the move
NEED = 300
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    fails += 0 if ok else 1


def info(text):
    print("     " + text)


env = dict(os.environ)
TOOLS = os.path.expanduser("~/.local/arm-gnu-toolchain-15.2.rel1-darwin-arm64-arm-none-eabi/bin")
if not shutil.which("arm-none-eabi-gcc") and os.path.isdir(TOOLS):
    env["PATH"] = TOOLS + os.pathsep + env["PATH"]

# ---------------------------------------------------------------- 1. the regions and where the moved code is
script = open("src/link/cave.ld.in").read()
m = re.search(r"DEAD1\s+\(rx\)\s*:\s*ORIGIN = (0x[0-9a-fA-F]+), LENGTH = (0x[0-9a-fA-F]+)", script)
d1 = (int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2), 16)) if m else (0, 0)
cave_py = open("patches/cave.py").read()
check("DEAD1 is 0x08095328..0x0809590f: the three helpers' whole closure, to where FUN_08095910 starts (cave.ld.in, "
      "patches/cave.py; test_deadcode.py proves it dead)",
      d1 == DEAD1 and '(0x08095328, 0x5E8, "dead1.bin")' in cave_py, (hex(d1[0]), hex(d1[1])))
nm = subprocess.run(["arm-none-eabi-nm", "out/cave.elf"], capture_output=True, text=True, env=env, check=True).stdout
sym = {l.split()[2]: int(l.split()[0], 16) & ~1 for l in nm.splitlines() if len(l.split()) == 3}
check("the moved code is linked in the dead ranges, not the cave: " + ", ".join(SYMS),
      all(lo <= sym.get(s, 0) < hi for s, (lo, hi) in SYMS.items()), {s: hex(sym.get(s, 0)) for s in SYMS})


# ---------------------------------------------------------------- 2. two builds: this layout and the one before
def build(kind, lists):
    d = os.path.join("out", "room", kind)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "firmware"))
    for sub in ("src", "patches"):
        shutil.copytree(sub, os.path.join(d, sub), ignore=shutil.ignore_patterns("__pycache__"))
    if lists:   # the layout before the move is only measured: since V2.3 it no longer fits the installer's CAVE, so it is
                # linked up to what the Blackbox physically has: the end of flash bank 1 (0x08100000, where bank 2 starts).
                # The shipped and dev builds keep the installer's CAVE (0xDE7B, test_imagesize.py).
        ld = os.path.join(d, "src", "link", "cave.ld.in")
        s, n = re.subn(r"(CAVE\s+\(rx\)\s*:\s*ORIGIN = 0x[0-9a-fA-F]+, LENGTH = )(0x[0-9a-fA-F]+)",
                       lambda m: m.group(1) + hex(CAVE_HI - int(re.search(r"ORIGIN = (0x[0-9a-fA-F]+)", m.group(1)).group(1), 16)), open(ld).read())
        assert n == 1
        open(ld, "w").write(s)
    shutil.copy2("patch.py", d)
    shutil.copy2("firmware/BLACKBOX-3.1.9.bin", os.path.join(d, "firmware"))
    sh = open("build.sh").read()
    for k, v in lists.items():
        sh, n = re.subn(rf'^{k}="[^"]*"', f'{k}="{v}"', sh, flags=re.M)
        assert n == 1, k
    open(os.path.join(d, "build.sh"), "w").write(sh)
    r = subprocess.run(["sh", "./build.sh"], cwd=d, capture_output=True, text=True,     # RELEASE=1: the release's pair
                       env={**env, "RELEASE": os.environ.get("RELEASE", "0"), "BANK2_NEW": "1"})
    if r.returncode == 0:
        r = subprocess.run([sys.executable, "patch.py", *SETS], cwd=d, capture_output=True, text=True, env=env)
    if r.returncode:
        print((r.stdout + r.stderr)[-800:])
        return None
    o = os.path.join(d, "out")
    sections = []
    text = open(os.path.join(o, "cave.map")).read()
    for mm in re.finditer(r"^ (\.\S+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S+\.o)$", text, re.M):
        a, n = int(mm.group(2), 16), int(mm.group(3), 16)
        if n and (STOCK_END <= a < CAVE_HI or DEAD1[0] <= a < DEAD1[1] or DEAD2[0] <= a < DEAD2[1]):
            sections.append((a, n, (mm.group(4).replace(o + "/", "out/"), mm.group(1))))
    sections.sort()
    return {"dir": o, "image": open(os.path.join(o, "+".join(SETS), "BLACKBOX.bin"), "rb").read(),
            "bank2": open(os.path.join(o, "bank2.bin"), "rb").read(), "cave": os.path.getsize(os.path.join(o, "cave.bin")),
            "sections": sections, "starts": [s[0] for s in sections], "by_key": {s[2]: s for s in sections}}


new = build("new", {})
ref = build("ref", OLD_LISTS)
if not new or not ref:
    check("both layouts build and patch", False)
    print(f"{fails} failed")
    sys.exit(1)


def loc(ctx, a):
    """an address as (input section, offset) when it is in one of ours, else itself"""
    i = bisect.bisect_right(ctx["starts"], a) - 1
    if i >= 0:
        s0, n, key = ctx["sections"][i]
        if a < s0 + n:
            return key, a - s0
    return "abs", a


def branch(img, at):
    """the target of a 32-bit B<c>.W / B.W / BL / BLX at at, else None"""
    h1, h2 = struct.unpack_from("<HH", img, at - BASE)
    if h1 >> 11 != 0b11110 or not h2 & 0x8000:
        return None
    s = (h1 >> 10) & 1
    j1, j2 = (h2 >> 13) & 1, (h2 >> 11) & 1
    if h2 & 0x5000 == 0:                                                  # B<c>.W (T3)
        off = (s << 20) | (j2 << 19) | (j1 << 18) | ((h1 & 0x3F) << 12) | ((h2 & 0x7FF) << 1)
        return at + 4 + (off - (1 << 21) if s else off)
    i1, i2 = 1 - (j1 ^ s), 1 - (j2 ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    off = off - (1 << 25) if s else off
    if h2 & 0x5000 == 0x4000:                                             # BLX: to ARM, from Align(PC, 4)
        return ((at + 4) & ~3) + off
    return at + 4 + off


def unexplained(a_lo, b_lo, n, skip=()):
    """byte addresses (in new) of [a_lo, a_lo + n) that differ from ref's [b_lo, ...) and are not a branch or a pointer
    word to the same place"""
    A, B = new["image"], ref["image"]
    done, bad = set(), []
    for i in range(0, n - 1, 2):
        a, b = a_lo + i, b_lo + i
        if any(lo <= a < hi for lo, hi in skip) or A[a - BASE:a - BASE + 2] == B[b - BASE:b - BASE + 2] or a in done:
            continue
        ok = False
        for k in (i - 2, i):
            if 0 <= k and k + 4 <= n:
                ta, tb = branch(A, a_lo + k), branch(B, b_lo + k)
                if ta is not None and tb is not None and loc(new, ta) == loc(ref, tb):
                    done.update((a_lo + k, a_lo + k + 2))
                    ok = True
                    break
        if not ok:
            w = (a & ~3) - a_lo
            if 0 <= w and w + 4 <= n and (b_lo + w) % 4 == 0:
                va = struct.unpack_from("<I", A, a_lo + w - BASE)[0]
                vb = struct.unpack_from("<I", B, b_lo + w - BASE)[0]
                la, lb = loc(new, va & ~1), loc(ref, vb & ~1)
                if (va ^ vb) & 1 == 0 and la == lb and la[0] != "abs":
                    done.update((a_lo + w, a_lo + w + 2))
                    ok = True
        if not ok:
            bad.append(a)
    return bad


check(f"both builds have the same input sections in bank 1's code, each the same size ({len(new['sections'])} of them)",
      sorted((k, n) for _, n, k in new["sections"]) == sorted((k, n) for _, n, k in ref["sections"]),
      set((k, n) for _, n, k in new["sections"]) ^ set((k, n) for _, n, k in ref["sections"]))
moved_at = {k: a for a, _, k in new["sections"] if os.path.basename(k[0])[:-2] in MOVED}
check("the moved objects' sections are in the dead ranges in this layout, and were in the cave before: " +
      ", ".join(f"{os.path.basename(k[0])} {a:#x} (was {ref['by_key'][k][0]:#x})" for k, a in sorted(moved_at.items())),
      len(moved_at) == len(MOVED) and all(MOVED[os.path.basename(k[0])[:-2]][0] <= a < MOVED[os.path.basename(k[0])[:-2]][1]
                                          and STOCK_END <= ref["by_key"][k][0] < CAVE_HI for k, a in moved_at.items()),
      {os.path.basename(k[0]): hex(a) for k, a in moved_at.items()})
bad_sec = {}
for a, n, key in new["sections"]:
    if key in ref["by_key"] and ref["by_key"][key][1] == n:
        b = unexplained(a, ref["by_key"][key][0], n)
        if b:
            bad_sec[f"{os.path.basename(key[0])} {key[1]}"] = [hex(x) for x in b[:4]]
check("every input section's bytes are the same in both, but for branches and pointer words to the same place",
      not bad_sec, bad_sec)
bad_stock = unexplained(BASE, BASE, STOCK_END - BASE, skip=(DEAD1, DEAD2))
check("stock's part (outside DEAD1 / DEAD2): every byte that differs is a hook's branch or a pointer word to the same "
      "place", not bad_stock, [hex(x) for x in bad_stock[:8]])
check("bank 2 is byte-identical (the same payload: BBEXTRA.BIN and the unit's bank 2 stay as they are)",
      new["bank2"] == ref["bank2"])
check("the image is stock's 728,696 bytes and the cave in both", len(new["image"]) == STOCK_END - BASE + new["cave"]
      and len(ref["image"]) == STOCK_END - BASE + ref["cave"])

# ---------------------------------------------------------------- 3. both images in lockstep, from the stock call sites
GPR = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
       UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP,
       UC_ARM_REG_LR)
APP, VIEW, POPUP, NAMES, SP0 = 0x24020088, 0x24050000, 0x24060000, 0x24062000, 0x2407E000
ROLL = VIEW + 0x38
HANDLES, POOLOBJ, POOL, PARAMS = 0x24040000, 0x24041000, 0x24042000, 0x24048000
SEQ_ID, ROW, COL, LAYER = 0x0112, 1, 2, 2
LIST = APP + ROW * 0x370 + COL * 0xB0 + 0x1C00 + LAYER * 0x2C + 0x18
CELL0 = APP + ROW * 0x370 + COL * 0xB0 + 0x1C00
RCC_AHB4ENR, PWR_CR1 = 0x580244E0, 0x58024800
NOTES = [(0, 200), (240, 200), (960, 200), (1920, 200), (3600, 200), (5000, 100)]


def rig(ctx, cond):
    o = ctx["dir"]
    e = Emu(os.path.join(o, "+".join(SETS), "BLACKBOX.bin"), os.path.join(o, "cave.elf"))
    uc = e.uc
    uc.mem_write(0x08100000, ctx["bank2"] if cond != "bank 2 erased" else b"\xff" * 0xC0000)
    e.meter_up()
    for a, n in ((0x38800000, 0x1000), (0x58024000, 0x1000)):
        uc.mem_map(a, n)
    if cond != "backup SRAM clock off":
        e.w32(RCC_AHB4ENR, 1 << 28)                     # what a booted unit has (od.c bkp_enable, the first boot hook)
        e.w32(PWR_CR1, 1 << 8)
    # the shown sequence (test_rotate.py's rig): Step Count 16, Step Len 1/16, notes past the loop end too
    for i, (start, length) in enumerate(NOTES):
        slot = (i * 5 + 3) % len(NOTES)
        uc.mem_write(POOL + 0x18 * slot, struct.pack("<BBHIIIHHI", 1, i % 7, 0, start, length, 100 + i, 36 + i, 90, 0))
        uc.mem_write(HANDLES + 2 * i, struct.pack("<H", slot))
    uc.mem_write(LIST, struct.pack("<IIIII", HANDLES, len(NOTES), 0, 0, POOLOBJ))
    uc.mem_write(POOLOBJ, struct.pack("<IIHH", POOL, len(NOTES), len(NOTES), 600))
    uc.mem_write(PARAMS, struct.pack("<HHI", 0xC0, 0, LAYER))
    uc.mem_write(CELL0 + 4, struct.pack("<IHH", PARAMS, 0, 1))
    uc.mem_write(VIEW + 0xB490, struct.pack("<IH", 0x080CFBA4, SEQ_ID))
    uc.mem_write(NAMES, b"".join(struct.pack("<I", 0x080CF290 + 8 * k) for k in range(9)))
    log = []

    def param_get():
        e.w32(e.arg(3), {0x86: 16, 0x85: 10, 0x88: 0}.get(e.arg(2), 0))
        e.ret(1)

    def recorder(name):
        def at():
            log.append((name, tuple(norm(ctx, uc.reg_read(r)) for r in GPR[:4])))
            e.ret(0)
        return at

    e.stubs[0x08099504] = param_get                     # the parameter read (as test_rotate.py)
    e.stubs[0x0804C798] = recorder("engine event")      # the engine's note update
    e.stubs[0x080BACD8] = recorder("stock length handler")
    e.stubs[0x080BD398] = recorder("stock menu fill")
    e.stubs[e.sym["pads_panels"] & ~1] = recorder("pads_panels")
    e.stubs[e.sym["seqmode_cross"] & ~1] = recorder("seqmode_cross")
    return e, log


def norm(ctx, v):
    l = loc(ctx, v & ~1)
    return (l, v & 1) if l[0] != "abs" else v


def run(ctx, cond, site, regs, event_mode=1):
    e, log = rig(ctx, cond)
    uc = e.uc
    uc.mem_write(VIEW + 0xB8B2, bytes([event_mode]))
    trace, writes = [], []
    uc.hook_add(UC_HOOK_CODE, lambda _u, a, _s, _d: trace.append(norm(ctx, a)), begin=0x08000000, end=0x081FFFFF)
    uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _a, a, n, v, _d: writes.append((a, n, norm(ctx, v & (1 << 8 * n) - 1))))
    for r in GPR:
        uc.reg_write(r, 0)
    for r, v in regs.items():
        uc.reg_write(r, v)
    uc.reg_write(UC_ARM_REG_SP, SP0)
    uc.reg_write(UC_ARM_REG_LR, 0x0807FFF1)
    err = None
    try:
        uc.emu_start(site | 1, site + 4, count=2_000_000)
    except Exception as x:                               # (reported, compared like the rest)
        err = str(x)
    out = tuple(norm(ctx, uc.reg_read(r)) for r in GPR) + (uc.reg_read(UC_ARM_REG_PC),)
    return {"trace": trace, "writes": writes, "regs": out, "log": log, "err": err}


R0, R1, R2, R6, R11 = UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R6, UC_ARM_REG_R11
CASES = [
    ("bl @0x080c179a: rotate_knob, Event on, 3 detents + 50 counts", 0x080C179A, {R0: ROLL, R1: 1250}, 1),
    ("bl @0x080c179a: rotate_knob, Event on, one detent back", 0x080C179A, {R0: ROLL, R1: -400}, 1),
    ("bl @0x080c179a: rotate_knob, Event off (stock's length handler)", 0x080C179A, {R0: ROLL, R1: 400}, 0),
    ("bl @0x080b8a9a: chop_modes_fill, the pad view's Mode popup", 0x080B8A9A, {R0: POPUP, R1: NAMES, R2: 9}, 1),
    ("bl @0x080a5a52: chop_modes_fill, the Waveform screen's Mode popup", 0x080A5A52, {R0: POPUP, R1: NAMES, R2: 9}, 1),
    ("bl @0x080b43a4: pads_panels_thunk", 0x080B43A4, {R6: VIEW}, 1),
    ("bl @0x0809fef6: seqmode_cross_thunk", 0x0809FEF6, {R0: APP, R1: VIEW + 0xB490, R11: 2}, 1),
]
for cond in ("bank 2 live", "bank 2 erased", "backup SRAM clock off"):
    for label, site, regs, ev in CASES:
        a, b = run(new, cond, site, regs, ev), run(ref, cond, site, regs, ev)
        moved = [t for t in a["trace"] if isinstance(t, tuple) and os.path.basename(t[0][0][0])[:-2] in MOVED]
        same = all(a[k] == b[k] for k in ("trace", "writes", "regs", "log", "err"))
        check(f"{cond}, {label}: both images run the same {len(a['trace'])} instructions ({len(moved)} of the moved "
              f"code), the same {len(a['writes'])} writes and calls {[c[0] for c in a['log']]}, and return the same way",
              same and not a["err"] and a["regs"][-1] == site + 4 and moved,
              {k: a[k] == b[k] for k in ("trace", "writes", "regs", "log", "err")} | {"err": a["err"],
                                                                                          "moved": len(moved)})

# ---------------------------------------------------------------- 4. the room
gain = ref["cave"] - new["cave"]
check(f"the cave is {gain} bytes smaller than the base layout's ({ref['cave']:,} -> {new['cave']:,}; at least {NEED})",
      gain >= NEED, gain)
info(f"{'RELEASE' if os.environ.get('RELEASE') == '1' else 'dev'} image {len(ref['image']):,} -> {len(new['image']):,} bytes (the installer's limit: 785,651)")
print(f"{fails} failed")
sys.exit(1 if fails else 0)
