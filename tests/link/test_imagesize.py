"""BLACKBOX.bin must be an image 1010music's SD installer takes: at most 785,651 bytes, in every build.

On the owner's unit, 2026-12-21, the installer took CYBERBOX images of 785,479 and 785,651 bytes and refused one of
785,663 bytes ("Unable to verify"), though all three end well inside bank 1 (0x08100000), the only limit the link held
the cave to until then. The real limit lies between the last two and is not known, so the largest image PROVEN to
install is the limit (src/link/cave.ld.in's CAVE region: stock's 728,696 bytes + a cave of at most 56,955 = 0xDE7B).
Checked:
 1. the CAVE region ends exactly where an image of 785,651 bytes ends, and the link holds every build to it: a cave of
    exactly 56,955 bytes links with cave.ld.in, one byte more does NOT (so no build, RELEASE or dev, whatever it
    holds, can make a bigger image without changing that region, which this check fails);
 2. the image this tree built (check.sh's, a dev build) is stock's 728,696 bytes + out/cave.bin and at most 785,651;
 3. a dev build and a RELEASE=1 BANK2_NEW=1 build of these sources, each made here in a copy (out/imagesize/) and
    patched as the release is: both at most 785,651 bytes (the room left under it is printed).
 4. THE CODE THAT MOVED to make the room (wavetable.c -> wavetable_b2.c, bank 2): voice start's sample lookup wt_find,
    the GUI frame's wt_poll, the pad editing view's draw padview_draw and the disk task's file command step file_cmd
    (after file_step's card loader) are stubs of rename_thunk.S's shared dispatcher, whose pairs are the stock function
    each replaced and its body in bank 2. Bank 2 erased (b2_live() 0): each goes straight to that stock function with
    r0-r3, sp, lr and the stack words as the caller left them, its result back to the caller, every byte of RAM above
    the caller's stack as it was and not one instruction of bank 2 run - what the C hooks did without bank 2. Bank 2
    live: each body does what the C hook did with it (the J3 block's Wavetable area to wt_source / wt_gui_step /
    wt_fileop, stock's lookup / step / draw when and only when the C did, with the same arguments; no J3 block: stock's
    alone; backup SRAM's clock found off: switched on first, as bank 1's j3_block did). The fake source's stream, now in bank 2: the same answers (ready, length 0, 6000 Hz, 2 channels, silence)
    and stock's "return 0" in its other slots. The whole paths with nothing stubbed: test_wtvoice.py, test_oscvoice.py,
    test_wtheap.py, test_wtdraw.py, test_wtshape.py, test_b2load.py.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import shutil
import struct
import subprocess

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP)

from emu import BASE, RET, Emu

SETS = "solo slice duck chord cond filter cpu od comp seqfix fx2 munchi master fault cave".split()
IMG = "out/" + "+".join(SETS) + "/BLACKBOX.bin"
LIMIT = 785651                 # bytes: the largest image the SD installer is proven to take (2026-12-21)
REFUSED = 785663               # ... and the smallest it is known to refuse
STOCK_LEN = 728696             # stock 3.1.9, which ends at 0x080F1E78; the cave is appended there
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

# ---------------------------------------------------------------- 1. the region, and the link holds every build to it
script = open("src/link/cave.ld.in").read()
region = re.search(r"CAVE\s+\(rx\)\s*:\s*ORIGIN = (0x[0-9a-fA-F]+), LENGTH = (0x[0-9a-fA-F]+)", script)
origin, length = (int(region.group(1), 16), int(region.group(2), 16)) if region else (0, 0)
check(f"src/link/cave.ld.in's CAVE region starts where stock's image ends ({origin:#x} = {BASE:#x} + {STOCK_LEN:,}) and ends "
      f"where an image of {LIMIT:,} bytes ends ({origin + length:#x}: a cave of at most {length:,} bytes)",
      origin == BASE + STOCK_LEN and origin + length - BASE == LIMIT, (hex(origin), hex(length)))


def link_cave(n):
    """Link a cave of n bytes of code with src/link/cave.ld.in, as build.sh links -> (linked, why not)"""
    d = "out/cavelimit"
    os.makedirs(d, exist_ok=True)
    open(f"{d}/big.s", "w").write(f'.section .text.big,"ax"\n.space {n}\n')
    subprocess.run(["arm-none-eabi-gcc", "-mcpu=cortex-m7", "-mthumb", "-c", "-o", f"{d}/big.o", f"{d}/big.s"], check=True,
                   env=env)
    open(f"{d}/t.ld", "w").write(script.replace("@B2_OBJS@", "").replace("@DEAD1_OBJS@", "").replace("@DEAD2_OBJS@", ""))
    r = subprocess.run(["arm-none-eabi-gcc", "-mcpu=cortex-m7", "-mthumb", "-nostdlib", "-T", f"{d}/t.ld", "-Wl,-e,0",
                        "-o", f"{d}/t.elf", f"{d}/big.o"], capture_output=True, text=True, env=env)
    return r.returncode == 0, " / ".join(l.split(": ", 1)[-1] for l in r.stderr.splitlines() if "CAVE" in l)


fits, over = link_cave(LIMIT - STOCK_LEN), link_cave(LIMIT - STOCK_LEN + 1)
check(f"a cave of exactly {LIMIT - STOCK_LEN:,} bytes links, one byte more does NOT ({over[1]}): no build can make an "
      f"image over {LIMIT:,} bytes", fits[0] and not over[0] and "CAVE" in over[1], (fits, over))
check(f"(the image the installer refused, {REFUSED:,} bytes, could not link now)", REFUSED > LIMIT)

# ---------------------------------------------------------------- 2. this tree's image
img = open(IMG, "rb").read()
cave = open("out/cave.bin", "rb").read()
stock = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
check(f"this tree's image: {len(img):,} bytes, at most {LIMIT:,} ({LIMIT - len(img)} to spare); stock's {STOCK_LEN:,} + "
      f"out/cave.bin ({len(cave):,}) and nothing after it", len(img) <= LIMIT and len(stock) == STOCK_LEN
      and len(img) == STOCK_LEN + len(cave) and img[STOCK_LEN:] == cave, (len(img), len(cave)))


# ---------------------------------------------------------------- 3. a dev build and a RELEASE build, made here
def build(kind, extra):
    """These sources built in a copy (out/imagesize/<kind>) with extra in the environment, then patched as the release
    is -> (image bytes, .cave size) or (None, why)"""
    d = os.path.join("out", "imagesize", kind)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "firmware"))
    for sub in ("src", "patches"):
        shutil.copytree(sub, os.path.join(d, sub), ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("build.sh", "patch.py"):
        shutil.copy2(f, d)
    shutil.copy2("firmware/BLACKBOX-3.1.9.bin", os.path.join(d, "firmware"))
    r = subprocess.run(["sh", "./build.sh"], cwd=d, capture_output=True, text=True, env={**env, **extra})
    if r.returncode:
        return None, (r.stdout + r.stderr)[-600:]
    size = re.search(r"^\.cave\s+(\d+)", r.stdout, re.M)
    r = subprocess.run([sys.executable, "patch.py", *SETS], cwd=d, capture_output=True, text=True, env=env)
    if r.returncode:
        return None, (r.stdout + r.stderr)[-600:]
    return open(os.path.join(d, "out", "+".join(SETS), "BLACKBOX.bin"), "rb").read(), int(size.group(1)) if size else 0


dev, rel = build("dev", {"RELEASE": "0"}), build("release", {"RELEASE": "1", "BANK2_NEW": "1"})
for name, (image, cave_len) in (("dev build", dev), ("RELEASE=1 BANK2_NEW=1 build", rel)):
    check(f"a {name} of these sources, patched as the release is: {len(image) if image else 0:,} bytes (cave {cave_len:,}),"
          f" at most {LIMIT:,}", image is not None and len(image) == STOCK_LEN + cave_len <= LIMIT,
          cave_len if image is None else len(image))
if rel[0] is not None and dev[0] is not None:
    info(f"room left under {LIMIT:,}: RELEASE {LIMIT - len(rel[0])} bytes, dev {LIMIT - len(dev[0])} bytes (the dev "
         f"build adds the USB peek / poke)")

# ---------------------------------------------------------------- 4. the code that moved to make the room
e = Emu(IMG, "out/cave.elf")
uc, sym = e.uc, e.sym
for a, n in ((0x38800000, 0x1000), (0x58024000, 0x1000), (0xC0000000, 0x4000000)):
    uc.mem_map(a, n)
B2LO, B2HI, CAVE_LO, CAVE_HI = 0x08100000, 0x081E0000, BASE + STOCK_LEN, BASE + LIMIT
MASTER, J3 = 0xC1000000, 0xC2000000
AREA = J3 + 0x40                                        # j3.h J3_WT
e.w32(0x38800F70, MASTER)                               # master.c's block (PRISM_MEM / PRISM_CHECK) ...
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)                   # ... and CYBERBOX's in it (j3.h J3_PTR_OFFSET)
e.w32(0x580244E0, 1 << 28)                              # backup SRAM clock on (od.c bkp_enable, the first boot hook)


def decode_bl(image, addr, tail=False):
    """the target of a bl at addr (tail: or of a b.w), else None"""
    h1, h2 = struct.unpack_from("<HH", image, addr - BASE)
    if h1 >> 11 != 0b11110 or (h2 & 0xD000) not in ((0xD000, 0x9000) if tail else (0xD000,)):
        return None
    s_, j1, j2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
    i1, i2 = 1 - (j1 ^ s_), 1 - (j2 ^ s_)
    imm = (s_ << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return addr + 4 + (imm - (1 << 25) if s_ else imm)


def calls_in(fn, n=0x80):
    """every bl / b.w target in the first n bytes of fn"""
    a0 = sym[fn] & ~1
    return {decode_bl(img, a, True) for a in range(a0, a0 + n, 2)} - {None}


# the four stubs: the stock function each replaced (with bank 2 not live) and its body in bank 2
MOVED = {"wt_find": 0x08055054, "wt_poll": 0x080708F4, "padview_draw": 0x080AEAF8, "file_cmd": 0x08092F5C}
FIRST = 12                     # rn_pairs: rename's eight, the empty pad's three and wave_name come first (test_rename.py)
missing = [n for n in (*MOVED, *(h + "_b2" for h in MOVED), "rn_pairs", "wt_stream", "file_step", "theme_compose",
                       "wt_source", "wt_gui_step", "wt_fileop", "wts_header_draw") if n not in sym]
if missing:                    # (a build from before the move: every check of it fails, none crashes)
    check("the moved code is in this build: the four stubs, their bodies in bank 2, the stream", False, missing)
    print(f"{fails} failed")
    sys.exit(1)
pairs = {h: struct.unpack("<II", uc.mem_read(sym["rn_pairs"] + 8 * (FIRST + k), 8)) for k, h in enumerate(MOVED)}
check("each stub is in bank 1 and its pair is the stock function it replaced and its body in bank 2 (wavetable_b2.c)",
      all(pairs[h] == (s | 1, sym.get(h + "_b2", 0) | 1) and CAVE_LO <= sym[h] < CAVE_HI and B2LO <= sym[h + "_b2"] < B2HI
          for h, s in MOVED.items()), {h: tuple(map(hex, v)) for h, v in pairs.items()})
check("...and the firmware reaches the stubs, not bank 2: voice start's bl @0x080588ca -> wt_find, the pad view's draw "
      "word 0x080f1288 -> padview_draw, theme_compose calls wt_poll, file_step goes on to file_cmd",
      decode_bl(img, 0x080588CA) == sym["wt_find"] & ~1
      and struct.unpack_from("<I", img, 0x080F1288 - BASE)[0] == sym["padview_draw"] | 1
      and sym["wt_poll"] & ~1 in calls_in("theme_compose", 0x100) and sym["file_cmd"] & ~1 in calls_in("file_step", 0x20),
      (decode_bl(img, 0x080588CA), hex(struct.unpack_from("<I", img, 0x080F1288 - BASE)[0])))

b2_ran = []
uc.hook_add(UC_HOOK_CODE, lambda _u, a, _s, _d: b2_ran.append(a) if len(b2_ran) < 4 else None, begin=B2LO, end=B2HI)
SP0, IN = 0x2407E000, (0x24071600, 0x24071700, 0x24071800, 0x24071900)
ON_STACK = struct.pack("<4I", 0x5EC0DA7A, 0xA5A50001, 0xA5A50002, 0xA5A50003)
RAM = ((0x24000000, 0x80000), (0x38800000, 0x1000), (J3, 0x1000))


def ram():
    out = []
    for a, n in RAM:
        b = bytearray(uc.mem_read(a, n))
        if a <= SP0 - 0x1000 < a + n:
            b[SP0 - 0x1000 - a:SP0 - a] = bytes(0x1000)    # the stub's own frame, below the caller's sp
        out.append(bytes(b))
    return out


def run(entry, regs=IN, stack=ON_STACK, count=2_000_000):
    for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), regs):
        uc.reg_write(reg, v & 0xFFFFFFFF)
    uc.mem_write(SP0, stack)
    uc.reg_write(UC_ARM_REG_SP, SP0)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start(entry | 1, RET, count=count)
    return uc.reg_read(UC_ARM_REG_PC) == RET, uc.reg_read(UC_ARM_REG_R0)


log = []


def recorder(name, value=0x5A5A, write=None):
    def at():
        regs = tuple(uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP,
                                              UC_ARM_REG_LR))
        log.append((name, regs, bytes(uc.mem_read(regs[4], 16))))
        if write:
            write(regs)
        e.ret(value() if callable(value) else value)
    return at


# ---- bank 2 erased: each stub is stock's call, exactly ----
B2_SAVED = bytes(uc.mem_read(B2LO, B2HI - B2LO))
uc.mem_write(B2LO, b"\xff" * (B2HI - B2LO))
e.meter_up()
e.call("b2_live")
check("bank 2 erased: b2_live() says no", uc.reg_read(UC_ARM_REG_R0) == 0)
bad = []
uc.mem_write(SP0, ON_STACK)                             # (the caller's stack words, there before the first snapshot)
for h, stock_fn in MOVED.items():
    e.stubs[stock_fn] = recorder(h)
    log.clear(), b2_ran.clear()
    before = ram()
    back, r0 = run(sym[h])
    got = log[0] if len(log) == 1 else None
    if not (back and got and got[1] == IN + (SP0, RET | 1) and got[2] == ON_STACK and r0 == 0x5A5A and ram() == before
            and not b2_ran):
        bad.append((h, back, got and [hex(x) for x in got[1]], hex(r0), ram() == before, [hex(a) for a in b2_ran]))
    e.stubs.pop(stock_fn)
check("...each of the four stubs goes straight to the stock function it replaced, entered with r0-r3, sp, lr and the "
      "stack words exactly as the caller left them; its result comes back untouched; every byte of RAM above the caller's "
      "stack as it was; not one instruction in bank 2", not bad, bad)
e.stubs[MOVED["file_cmd"]] = recorder("step")
log.clear(), b2_ran.clear()
back, _ = run(sym["file_step"], (0x2401F508, 0x11, 0x22, 0x33))
check("...file_step: the card loader's look (nothing to do here), then stock's step with its argument; nothing in bank 2",
      back and [(n, r[0]) for n, r, _ in log] == [("step", 0x2401F508)] and not b2_ran, (log, b2_ran))
e.stubs.pop(MOVED["file_cmd"])

# ---- bank 2 live: each body does what the C hook did ----
uc.mem_write(B2LO, B2_SAVED)
e.meter_up()
e.call("b2_live")
check("bank 2 back: b2_live() says yes", uc.reg_read(UC_ARM_REG_R0) == 1)
SRC, OUT, POOL = J3 + 0xA0 + 0x40, 0x24071A00, 0x24071B00
want = {"src": SRC, "step": 0}
B2CALLS = {"wt_source": lambda: want["src"], "wt_gui_step": 0, "wt_fileop": lambda: want["step"], "wts_header_draw": 0}
for n, v in B2CALLS.items():
    e.stubs[sym[n] & ~1] = recorder(n, v)
for h, stock_fn in MOVED.items():
    e.stubs[stock_fn] = recorder("stock", 0x77)


def calls():
    return [(n, r[:4] if n != "stock" else r[:4] + (struct.unpack_from("<I", s)[0],)) for n, r, s in log]


def find(pad_id, note=60, vel=100):
    log.clear()
    uc.mem_write(OUT, b"\0" * 4)
    back, r0 = run(sym["wt_find"], (POOL, pad_id, note, vel), struct.pack("<I", OUT) + bytes(12))
    return back, r0, struct.unpack("<I", uc.mem_read(OUT, 4))[0], calls()


got = find(0x0012)
check("wt_find, a pad wt_source makes a fake source for: wt_source(the J3 block's Wavetable area, the pad id, wt_stream); "
      "the source in the voice's slot, 1 back; stock's lookup not run",
      got[:3] == (True, 1, SRC) and [(n, r[:3]) for n, r in got[3]] == [("wt_source", (AREA, 0x0012, sym["wt_stream"]))],
      got)
want["src"] = 0
got = find(0x0013, 64, 90)
check("...a pad it does not: stock's lookup with the five arguments as the voice start gave them, its answer back",
      got[:3] == (True, 0x77, 0) and [(n, r if n == "stock" else r[:3]) for n, r in got[3]] == [
          ("wt_source", (AREA, 0x0013, sym["wt_stream"])), ("stock", (POOL, 0x0013, 64, 90, OUT))], got)
e.w32(0x38800F74, 0)                                    # master's block fails its check: no J3 block
got = find(0x0012)
check("...no J3 block: stock's lookup alone", got[:3] == (True, 0x77, 0) and got[3] == [("stock", (POOL, 0x0012, 60, 100, OUT))], got)
log.clear()
run(sym["wt_poll"])
none_poll = calls()
log.clear()
want["step"] = 1
RD, WR = 0x2401F508 + 0x120, 0x2401F508 + 0x124         # the disk task's commands: one is asked for from here on
e.w32(WR, e.r32(RD) + 1)
run(sym["file_cmd"], (0x2401F508, 1, 2, 3))
none_step = calls()
e.w32(0x38800F74, MASTER ^ 0x5052534D)
log.clear()
run(sym["wt_poll"])
check("wt_poll: wt_gui_step(the Wavetable area) once a frame; with no J3 block nothing (not stock's either: the C poll "
      "did nothing)", [(n, r[0]) for n, r in calls()] == [("wt_gui_step", AREA)] and none_poll == [], (calls(), none_poll))
for ret, expect in ((1, [("wt_fileop", (AREA, 0x2401F508))]),
                    (0, [("wt_fileop", (AREA, 0x2401F508)), ("stock", (0x2401F508,))])):
    want["step"] = ret
    log.clear()
    run(sym["file_cmd"], (0x2401F508, 1, 2, 3))
    check(f"file_cmd, wt_fileop(the Wavetable area, the manager) says {ret}: " + ("not now, stock's step does not run"
          if ret else "stock's step runs with the manager (all it reads: test_b2load.py)"),
          [(n, r[:2] if n == "wt_fileop" else r[:1]) for n, r in calls()] == expect, calls())
e.w32(WR, e.r32(RD))
log.clear()
run(sym["file_cmd"], (0x2401F508, 1, 2, 3))
stock_step = bytes(uc.mem_read(MOVED["file_cmd"] & ~1, 16))
check("...no command asked for: stock's step is not called (2.10, bigproj.c), whose own first look would end it: rd == wr, return",
      calls() == [("wt_fileop", (AREA, 0x2401F508, *calls()[0][1][2:]))] and stock_step == bytes.fromhex("f8b5d0f82421d0f820319a4200d1f8bd"),
      (calls(), stock_step.hex()))
e.w32(WR, e.r32(RD) + 1)
check("...no J3 block: stock's step with the manager, wt_fileop not asked",
      [(n, r[0]) for n, r in none_step] == [("stock", 0x2401F508)], none_step)
log.clear()
run(sym["padview_draw"], (0x24072000, 0x24072100, 5, 6))
check("padview_draw: stock's draw (its children) with the view and the draw context, THEN the header's wave with the same",
      [(n, r[:2]) for n, r in calls()] == [("stock", (0x24072000, 0x24072100)), ("wts_header_draw", (0x24072000, 0x24072100))],
      calls())
# bank 1's j3_block switched backup SRAM on (master_block -> od.c bkp_enable) before its checks; so do the bodies
off = []
want["src"], want["step"] = SRC, 1
for h, regs, stack in (("wt_find", (POOL, 0x0012, 60, 100), struct.pack("<I", OUT) + bytes(12)), ("wt_poll", IN, ON_STACK),
                       ("file_cmd", (0x2401F508, 1, 2, 3), ON_STACK)):
    e.w32(0x580244E0, 0), e.w32(0x58024800, 0)          # RCC_AHB4ENR BKPRAMEN off, PWR_CR1 DBP off
    log.clear()
    run(sym[h], regs, stack)
    off.append((h, [n for n, _r, _s in log], hex(e.r32(0x580244E0) & 0xFFFFFFFF), hex(e.r32(0x58024800))))
e.w32(0x580244E0, 1 << 28)
check("...with backup SRAM's clock found off: each body switches it on and backup-domain writes with it, then finds the "
      "J3 block, as bank 1's j3_block did (wt_source / wt_gui_step / wt_fileop asked, not stock's call alone)",
      off == [("wt_find", ["wt_source"], "0x10000000", "0x100"), ("wt_poll", ["wt_gui_step"], "0x10000000", "0x100"),
              ("file_cmd", ["wt_fileop"], "0x10000000", "0x100")], off)
for n in B2CALLS:
    e.stubs.pop(sym[n] & ~1)
for stock_fn in MOVED.values():
    e.stubs.pop(stock_fn)

# ---- the fake source's stream, in bank 2 now: the same answers ----
vt = struct.unpack("<I", uc.mem_read(sym["wt_stream"], 4))[0]
slots = struct.unpack("<11I", uc.mem_read(vt, 44))
check("wt_stream and its 11-slot vtable are in bank 2; slots 0, 1, 3, 4, 7, 9, 10 are stock's \"return 0\" (0x080708f4), "
      "2 / 5 / 6 / 8 (read, info, rate, channels) bank 2's",
      B2LO <= sym["wt_stream"] < B2HI and B2LO <= vt < B2HI and all(slots[i] == 0x080708F5 for i in (0, 1, 3, 4, 7, 9, 10))
      and all(B2LO <= slots[i] < B2HI for i in (2, 5, 6, 8)), [hex(s) for s in slots])
uc.mem_write(0x24071C00, b"\xee" * 8)
run(slots[5], (0x24071C00, sym["wt_stream"], 0x240, 0))
info_ret = struct.unpack("<2i", uc.mem_read(0x24071C00, 8))
_, rate = run(slots[6], (sym["wt_stream"], 0x240, 0, 0))
_, chans = run(slots[8], (sym["wt_stream"], 0x240, 0, 0))
L, R, N = 0x24071D00, 0x24071E00, 37
uc.mem_write(L, b"\xee" * 0x100), uc.mem_write(R, b"\xee" * 0x100)
_, got_n = run(slots[2], (sym["wt_stream"], 0, 1234, 0), struct.pack("<4I", 0x240, L, R, N))
check("...its answers: info ready with length 0 (stock's 0x10000000), 6000 Hz, 2 channels, and a read of n frames is n "
      "zeros in each channel and n back, nothing past them",
      info_ret == (0, 0) and rate == 6000 and chans == 2 and got_n == N
      and bytes(uc.mem_read(L, 0x100)) == bytes(4 * N) + b"\xee" * (0x100 - 4 * N)
      and bytes(uc.mem_read(R, 0x100)) == bytes(4 * N) + b"\xee" * (0x100 - 4 * N), (info_ret, rate, chans, got_n))

print(f"{fails} failed" if fails else "all passed")
sys.exit(1 if fails else 0)
