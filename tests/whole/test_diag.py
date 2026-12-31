"""The on-screen diagnostics of the release (RELEASE=1 ./build.sh, which builds FAULT_SHOW=1 in; first as DIAG25): fault.c's screen.

One install on a unit has to name the failing code. So in the release a fault (FFFF's successor: the record's "FLT1"
row) and a watchdog early wakeup ("WDG1") each draw their record on the screen and hold until power-off. The card
loader's deliberate restart (its first write at install) draws nothing and resets at once, as before: its own screen
("bbbbbbbb", held ~8 s, then the reset) is built only with DIAG_RESTART=1 (it does not fit the shipped image), and the
checks of that screen run only when out/ is such a build; on the shipped build they are replaced by "no screen, the
reset at once". This suite runs against the build in out/. On a build without the screen (the plain dev build that
./check.sh makes), it builds the shipped configuration (RELEASE=1 BANK2_NEW=1) in a temporary copy of the tree and runs
there, so the full suite always proves the shipped screen; it FAILS if that build has no screen.

  A. the build: its name, the installer's limit, the screen's code last in the cave, the vectors.
  B. the screen in isolation (emu.py): every pixel against an independent spec of the font, for random and edge words;
     each cache line cleaned after its last write; the watchdog fed often enough that the hold cannot be reset by it;
     a layer that is not set up left alone; drawn again 2^22 feeds later; a timed hold timed by the cycle counter.
  C. the recorders in this build: fault_record and wdg_record write their records, show them and never reset;
     DIAG_RESTART=1 only: diag_snap / diag_restart show the state that decided a write, with interrupts off, then
     return to the reset.
  D. the whole firmware (fwrig): a normal paired boot runs no screen; a fault injected in bank 2 code on the screen task
     and on the audio task, a fault inside the 16-pass pairing scan and a forced watchdog early wakeup each draw their
     record and hold; the loader's first write resets at once with no screen (DIAG_RESTART=1: shows bbbbbbbb, holds
     and only then asks for the reset); a unit with no BBEXTRA.BIN boots unpaired with no screen.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import random
import re
import shutil
import struct
import subprocess
import tempfile

import numpy as np
from unicorn import (UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc,
                     UcError)
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_MSP, UC_ARM_REG_PC, UC_ARM_REG_PSP, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP,
                               UC_CPU_ARM_CORTEX_M7)

from emu import RET, Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
ELF = "out/cave.elf"
LIMIT = 785_651
LTDC_L1, WWDG_CR, DCCMVAC, DWT_CYC, AIRCR = 0x50001084, 0x50003000, 0xE000EF68, 0xE0001004, 0xE000ED0C
FB1, FB2 = 0xC0025B00, 0xC0070F00                    # where stock's init puts the two layers (fwrig, after boot)
W, H = 320, 240
FAULT, WDG, BOOT, DREC = 0x38800F78, 0x38800FB8, 0x38800FD8, 0x388003C4
B2CHK = 0x2405FFF3
FLT1, WDG1, BBBB = 0x31544C46, 0x31474457, 0xBBBBBBBB
HOLD = 3_200_000_000

# The font, written down independently of the image: 3 x 5, b and d lower case.
GLYPHS = {
    0x0: ("###", "#.#", "#.#", "#.#", "###"), 0x1: (".#.", "##.", ".#.", ".#.", "###"),
    0x2: ("###", "..#", "###", "#..", "###"), 0x3: ("###", "..#", "###", "..#", "###"),
    0x4: ("#.#", "#.#", "###", "..#", "..#"), 0x5: ("###", "#..", "###", "..#", "###"),
    0x6: ("###", "#..", "###", "#.#", "###"), 0x7: ("###", "..#", ".#.", ".#.", ".#."),
    0x8: ("###", "#.#", "###", "#.#", "###"), 0x9: ("###", "#.#", "###", "..#", "###"),
    0xA: (".#.", "#.#", "###", "#.#", "#.#"), 0xB: ("#..", "#..", "###", "#.#", "###"),
    0xC: ("###", "#..", "#..", "#..", "###"), 0xD: ("..#", "..#", "###", "#.#", "###"),
    0xE: ("###", "#..", "###", "#..", "###"), 0xF: ("###", "#..", "###", "#..", "#.."),
}
DECODE = {g: d for d, g in GLYPHS.items()}

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def info(msg):
    print("INFO " + msg)


def expected_screen(words):
    """The whole 320 x 240 picture for ten words: 4 x 4 blocks, rows 6 blocks tall (gap first), digits 4 wide."""
    img = np.full((H, W), 0x8000, dtype=np.uint16)
    for r, v in enumerate(words):
        for c in range(8):
            g = GLYPHS[(v >> (28 - 4 * c)) & 15]
            for by in range(5):
                for bx in range(3):
                    if g[by][bx] == "#":
                        y0, x0 = (6 * r + 1 + by) * 4, (4 * c + 1 + bx) * 4
                        img[y0:y0 + 4, x0:x0 + 4] = 0xFFFF
    return img


def read_screen(uc, base):
    return np.frombuffer(bytes(uc.mem_read(base, W * H * 2)), dtype="<u2").reshape(H, W)


def decode(img):
    """Read the ten words back off a picture, the way a photo is read: None where a cell is not a known glyph."""
    words = []
    for r in range(10):
        v = 0
        for c in range(8):
            rows = []
            for by in range(5):
                s = ""
                for bx in range(3):
                    y0, x0 = (6 * r + 1 + by) * 4, (4 * c + 1 + bx) * 4
                    blk = img[y0:y0 + 4, x0:x0 + 4]
                    s += "#" if (blk == 0xFFFF).all() else "." if (blk == 0x8000).all() else "?"
                rows.append(s)
            d = DECODE.get(tuple(rows))
            if d is None:
                return None
            v = v << 4 | d
        words.append(v)
    return words


check("the sixteen glyphs of the spec are all different (a photo of one cannot be read as another)",
      len(DECODE) == 16)

# ------------------------------------------------------------------------------------------------ A. the build
img = open(IMAGE, "rb").read()
e = Emu(IMAGE, ELF)
uc = e.uc
if "diag_screen" not in e.sym and not os.environ.get("TEST_DIAG_SHIPPED"):
    # out/ is a build without the screen (./check.sh's plain dev build): prove the shipped one instead, built from
    # these very sources in a temporary copy (out/ here is left alone: other suites may be reading it)
    info("out/ has no screen (a plain build): building the shipped configuration, RELEASE=1 BANK2_NEW=1, in a copy")
    tmp = tempfile.mkdtemp(prefix="test_diag_")
    try:
        work = os.path.join(tmp, "tree")
        shutil.copytree(".", work, symlinks=True, ignore=shutil.ignore_patterns(
            "out", ".git", ".venv", "ghidra", "research", "docs", "__pycache__", "out_*.log"))
        env = dict(os.environ, RELEASE="1", BANK2_NEW="1", TEST_DIAG_SHIPPED="1")
        for k in ("FAULT_SHOW", "DIAG_RESTART", "RELEASE_NAME"):
            env.pop(k, None)
        b = subprocess.run(["./build.sh"], cwd=work, env=env, capture_output=True, text=True)
        p = b.returncode == 0 and subprocess.run(
            [sys.executable, "-B", "patch.py", "solo", "slice", "duck", "chord", "cond", "filter", "cpu", "od", "comp",
             "seqfix", "fx2", "munchi", "master", "fault", "cave"], cwd=work, env=env, capture_output=True, text=True)
        if not p or p.returncode != 0:
            check("the shipped configuration builds and patches (RELEASE=1 BANK2_NEW=1)", False,
                  (b.stdout + b.stderr)[-800:] if b.returncode else (p.stdout + p.stderr)[-800:])
            sys.exit(1)
        r = subprocess.run([sys.executable, "-B", os.path.abspath(__file__)], cwd=work, env=env)
        sys.exit(r.returncode)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
# DIAG_RESTART=1 (a diagnostic build, not shipped): the card loader's restart shows its own screen first
DR = "diag_restart" in e.sym
check(f"the image is within the installer's limit: {len(img):,} <= {LIMIT:,} bytes ({LIMIT - len(img)} left)",
      len(img) <= LIMIT)
DIAG_SYMS = ("diag_screen", "diag_draw") + (("diag_snap", "diag_restart") if DR else ())
check("this is the screen build: diag_screen and diag_draw are linked" + (", and (DIAG_RESTART=1) diag_snap and "
      "diag_restart" if DR else "; diag_snap / diag_restart are not (the loader's screen: DIAG_RESTART=1 builds only)"),
      all(k in e.sym for k in DIAG_SYMS) and (DR or "diag_snap" not in e.sym),
      [k for k in DIAG_SYMS if k not in e.sym])
if fails:
    print(f"\n{fails} failure(s)")
    sys.exit(1)
NAME = re.search(r'#define RELEASE_NAME "([^"]*)"', open("src/core/release.h").read()).group(1)
check(f"TOOLS and the knob pages name it {NAME} (release.h), a public build", e.cstr(e.sym["fw_version"]) == NAME
      and e.r8(e.sym["release_build"]) == 1, e.cstr(e.sym["fw_version"]))
cave_syms = {k: v for k, v in e.sym.items() if 0x080F1E78 <= v < 0x08100000}
diag_lo = min(cave_syms[k] for k in DIAG_SYMS)
size = subprocess.run(["arm-none-eabi-size", "-A", ELF], capture_output=True, text=True).stdout
cave_end = 0x080F1E78 + int(next(l.split()[1] for l in size.splitlines() if l.startswith(".cave")))
check("the screen's code is the last thing in the cave, so the build moves nothing else for it",
      all(v < diag_lo for k, v in cave_syms.items() if not k.startswith("diag_")) and cave_end - diag_lo < 320,
      f"diag from {diag_lo:#x}, cave end {cave_end:#x}")
vec = struct.unpack_from("<5I", img, 0x0C)
irq0 = struct.unpack_from("<I", img, 0x40)[0]
check("HardFault / MemManage / BusFault / UsageFault go to fault_handler, IRQ 0 (WWDG1) to wdg_handler",
      vec[:4] == (e.sym["fault_handler"] | 1,) * 4 and irq0 == e.sym["wdg_handler"] | 1, [hex(v) for v in vec[:4]])

# ------------------------------------------------------------------------------------------------ B. the screen alone
for a, n in ((0x50001000, 0x1000), (0x50003000, 0x1000), (0x38800000, 0x1000), (0x58024000, 0x1000),
             (0xC0000000, 0x100000)):
    uc.mem_map(a, n)
DIAG_LO, DIAG_HI = diag_lo, cave_end


def layers(pf1=3, pf2=3, cr1=1, cr2=1):
    for n, (pf, cr, fb) in enumerate(((pf1, cr1, FB1), (pf2, cr2, FB2))):
        b = LTDC_L1 + 0x80 * n
        e.w32(b, cr)
        e.w32(b + 0x10, pf)
        e.w32(b + 0x28, fb)
        e.w32(b + 0x2C, 0x02800287)
        e.w32(b + 0x30, 0xF0)


class Watch:
    """Instructions run (in the screen's code), watchdog feeds, cache cleans, the last write to each FB line."""

    def __init__(self, count_instr=True):
        self.n = 0
        self.feeds = []
        self.cleans = {}
        self.last_write = {}
        self.aircr = []
        self.primask_at_first_fb = None
        self.hooks = [uc.hook_add(UC_HOOK_MEM_WRITE, self._w, begin=WWDG_CR, end=WWDG_CR + 3),
                      uc.hook_add(UC_HOOK_MEM_WRITE, self._w, begin=DCCMVAC, end=DCCMVAC + 3),
                      uc.hook_add(UC_HOOK_MEM_WRITE, self._w, begin=AIRCR, end=AIRCR + 3),
                      uc.hook_add(UC_HOOK_MEM_WRITE, self._fb, begin=0xC0000000, end=0xC00FFFFF)]
        if count_instr:
            self.hooks.append(uc.hook_add(UC_HOOK_CODE, self._i, begin=DIAG_LO, end=DIAG_HI))

    def _i(self, *_):
        self.n += 1

    def _w(self, _uc, _a, addr, _s, value, _u):
        if addr == WWDG_CR:
            self.feeds.append((self.n, value & 0xFFFFFFFF))
        elif addr == DCCMVAC:
            self.cleans.setdefault(value & ~31, self.n)
            self.cleans[value & ~31] = self.n
        else:
            self.aircr.append(value & 0xFFFFFFFF)

    def _fb(self, _uc, _a, addr, _s, _v, _u):
        self.last_write[addr & ~31] = self.n
        if self.primask_at_first_fb is None:
            self.primask_at_first_fb = e.primask

    def done(self):
        for h in self.hooks:
            uc.hook_del(h)

    def max_gap(self):
        pts = [n for n, _ in self.feeds]
        return max((b - a for a, b in zip(pts, pts[1:])), default=None), (pts[0] if pts else None)


def draw(words):
    rec = 0x38800800
    uc.mem_write(rec, struct.pack("<10I", *words))
    uc.mem_write(FB1, b"\x34\x12" * (W * H))
    uc.mem_write(FB2, b"\x34\x12" * (W * H))
    e.call("diag_draw", rec, count=6_000_000)


# B1: the picture, pixel for pixel, against the spec - random words and the edges
rng = random.Random(25)
cases = [[0] * 10, [0xFFFFFFFF] * 10, [0x01234567, 0x89ABCDEF, 0xFEDCBA98, 0x76543210, 0x80000001, 0x7FFFFFFE,
                                      0x08100000, 0x080F1E78, 0xC63B1245, 0xBBBBBBBB]]
cases += [[rng.getrandbits(32) for _ in range(10)] for _ in range(24)]
layers()
bad, n_cases = [], 0
for words in cases:
    draw(words)
    want = expected_screen(words)
    for fb in (FB1, FB2):
        got = read_screen(uc, fb)
        if not np.array_equal(got, want) or decode(got) != words:
            bad.append((hex(words[0]), hex(fb), int((got != want).sum())))
    n_cases += 1
check(f"every pixel of both layers is the spec's picture, and the photo reads back as the words ({n_cases} records,"
      f" {2 * n_cases * W * H:,} pixels)", not bad, bad[:3])

# B2: cache lines, the watchdog, the cost
layers()
wt = Watch()
draw(cases[3])
wt.done()
lines = {a for fb in (FB1, FB2) for a in range(fb, fb + W * H * 2, 32)}
late = [hex(a) for a in lines if a not in wt.cleans or wt.cleans[a] < wt.last_write.get(a, -1)]
check(f"each of the {len(lines):,} 32-byte lines of both frame buffers is cleaned to the SDRAM after its last write",
      not late, late[:4])
gap, first = wt.max_gap()
if gap is None:                                      # fewer than two feeds: the whole draw is one gap
    gap, first = wt.n, first if first is not None else wt.n
check(f"the watchdog is fed every line: {len(wt.feeds)} feeds in a draw of {wt.n:,} instructions, the longest gap "
      f"{gap:,} instructions (at 1 instruction a cycle, {gap / 400e6 * 1e6:.0f} us; the window watchdog needs one in "
      f"about 280 ms)", len(wt.feeds) >= 2 * H and gap < 20_000 and first < 200 and all(v == 0xFF for _, v in wt.feeds),
      (len(wt.feeds), gap, first))
info(f"one draw of both layers: {wt.n:,} instructions ({wt.n / 2 / W / H:.1f} per pixel)")

# B3: a layer not set up yet (PFCR 0, as at reset) is left alone, and so is everything outside the frame buffers
layers(pf1=0, cr1=0)
e.w32(LTDC_L1 + 0x28, 0)
uc.mem_write(FB1, b"\x34\x12" * (W * H))
uc.mem_write(FB2, b"\x34\x12" * (W * H))
guard = bytes(uc.mem_read(FB2 + W * H * 2, 0x100))
wt = Watch(count_instr=False)
e.call("diag_draw", 0x38800800, count=6_000_000)
wt.done()
check("a layer whose PFCR is not ARGB1555 (not set up: CFBAR 0) is not drawn, the other one is",
      bytes(uc.mem_read(FB1, W * H * 2)) == b"\x34\x12" * (W * H) and decode(read_screen(uc, FB2)) is not None)
check("nothing past the frame buffer's 153,600 bytes is written", bytes(uc.mem_read(FB2 + W * H * 2, 0x100)) == guard
      and max(wt.last_write) < FB2 + W * H * 2)
layers()

# B4: the hold for ever: drawn again 2^22 feeds later, never a reset, fed throughout
draws = []
hk = uc.hook_add(UC_HOOK_CODE, lambda *_: draws.append(1), begin=e.sym["diag_draw"], end=e.sym["diag_draw"])
wt = Watch(count_instr=False)
uc.mem_write(0x38800800, struct.pack("<10I", *cases[2]))
uc.reg_write(UC_ARM_REG_SP, 0x2407F000)
uc.reg_write(UC_ARM_REG_R0, 0x38800800)
uc.reg_write(UC_ARM_REG_R1, 0)
uc.reg_write(UC_ARM_REG_LR, RET | 1)
uc.emu_start(e.sym["diag_screen"] | 1, RET, count=48_000_000)
wt.done()
uc.hook_del(hk)
check(f"held for ever (cycles 0): {len(draws)} draws in 48 M instructions - drawn, then again after 2^22 feeds - never "
      f"returns, never asks for a reset, {len(wt.feeds):,} feeds", len(draws) >= 2
      and uc.reg_read(UC_ARM_REG_PC) != RET and not wt.aircr and len(wt.feeds) > 1 << 22,
      (len(draws), hex(uc.reg_read(UC_ARM_REG_PC)), wt.aircr))
dis = subprocess.run(["arm-none-eabi-objdump", "-d", "--disassemble=diag_screen", ELF], capture_output=True,
                     text=True).stdout
body = [l.split("\t", 2)[-1] for l in dis.splitlines() if l.startswith(" 8")]
check(f"diag_screen is {len(body)} instructions; its hold loop feeds on every pass (objdump): the gap there is a few "
      "cycles", 15 <= len(body) <= 25 and sum("str\tr3, [r2" in l for l in body) == 1, body)

# B5: the timed hold - by the cycle counter, about 8 s
STEP = 1_000_000


def dwt_tick(_uc, _a, addr, _s, _v, _u):
    v = struct.unpack("<I", uc.mem_read(DWT_CYC, 4))[0]
    uc.mem_write(DWT_CYC, struct.pack("<I", (v + STEP) & 0xFFFFFFFF))


e.w32(DWT_CYC, 0xFFFF0000)                          # wraps during the hold
hk = uc.hook_add(UC_HOOK_MEM_READ, dwt_tick, begin=DWT_CYC, end=DWT_CYC + 3)
wt = Watch(count_instr=False)
e.call("diag_screen", 0x38800800, HOLD, count=40_000_000)
wt.done()
uc.hook_del(hk)
elapsed = (struct.unpack("<I", uc.mem_read(DWT_CYC, 4))[0] - 0xFFFF0000) & 0xFFFFFFFF
check(f"a timed hold returns once the cycle counter has run 3.2e9 cycles (8 s at 400 MHz) and not before, across its "
      f"wrap: {elapsed:,} cycles counted, {len(wt.feeds):,} feeds", HOLD <= elapsed <= HOLD + 3 * STEP
      and len(wt.feeds) >= HOLD // STEP - 2 and not wt.aircr, elapsed)

# ------------------------------------------------------------------------------------------------ C. the recorders
uc.mem_map(0x30000000, 0x1000)
FRAME = 0x30000100                                   # an exception frame where frame_ok takes one (SRAM1, as test_fault)


def run_hold(fn, *args, count=8_000_000):
    """A recorder that should end in the screen's endless hold: run it for `count` instructions."""
    for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1), args):
        uc.reg_write(reg, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, 0x2407F000)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    try:
        uc.emu_start(e.sym[fn] | 1, RET, count=count)
    except UcError as ex:
        return str(ex)
    return "returned" if uc.reg_read(UC_ARM_REG_PC) == RET else None


uc.mem_write(FRAME, struct.pack("<8I", 0xA0, 0xA1, 0xA2, 0xA3, 0x0C, 0x0810_4F15, 0x0810_4F3A, 0x6100_0000))
uc.mem_write(0xE000ED28, struct.pack("<2I", 0x00008200, 0x40000000))
uc.mem_write(0xE000ED34, struct.pack("<2I", 0xDEAD0000, 0x0811_2340))
uc.mem_write(FAULT, bytes(64))
wt = Watch(count_instr=False)
err = run_hold("fault_record", FRAME, 0xFFFFFFFD)
wt.done()
rec = struct.unpack("<10I", uc.mem_read(FAULT, 40))
shown = [decode(read_screen(uc, fb)) for fb in (FB1, FB2)]
check("fault_record: the record lands (FLT1, PC, LR, xPSR, CFSR, HFSR, MMFAR, BFAR, EXC_RETURN, SP) ...",
      rec == (FLT1, 0x08104F3A, 0x08104F15, 0x61000000, 0x8200, 0x40000000, 0xDEAD0000, 0x08112340, 0xFFFFFFFD, FRAME),
      [hex(x) for x in rec])
check("... both layers show exactly those ten words, it holds (no return, no SYSRESETREQ) and feeds the dog",
      err is None and shown == [list(rec)] * 2 and not wt.aircr and len(wt.feeds) > 2 * H, (err, wt.aircr, shown[0]))
uc.mem_write(FAULT, bytes(64))
uc.mem_write(0xE000ED28, struct.pack("<I", 0x00001000))
err = run_hold("fault_record", 0x10000000, 0xFFFFFFF1)
rec = struct.unpack("<10I", uc.mem_read(FAULT, 40))
check("a frame pointer it cannot read (a stacking fault): no fault inside the handler, the record and the screen still "
      "come, PC shown as 0", err is None and rec[0] == FLT1 and rec[1] == 0 and rec[4] == 0x1000 and rec[9] == 0x10000000
      and decode(read_screen(uc, FB2)) == list(rec), (err, [hex(x) for x in rec]))

# an interrupt handler that faults: the frame on the MAIN stack (DTCM, 0x2001f800..0x20020000), EXC_RETURN fffffff1;
# the recorder and the screen then run on that same stack, below the frame
uc.mem_map(0x2001F000, 0x1000)
MSPF = 0x2001FF40
uc.mem_write(MSPF, struct.pack("<8I", 0xB0, 0xB1, 0xB2, 0xB3, 0x0C, 0x08046A11, 0x08046A20, 0x0100002F))
uc.mem_write(0xE000ED28, struct.pack("<2I", 0x00000082, 0x40000000))
uc.mem_write(0xE000ED34, struct.pack("<2I", 0x00000000, 0x00000000))
uc.mem_write(FAULT, bytes(64))
frame_before = bytes(uc.mem_read(MSPF, 32))
uc.reg_write(UC_ARM_REG_R0, MSPF)
uc.reg_write(UC_ARM_REG_R1, 0xFFFFFFF1)
uc.reg_write(UC_ARM_REG_SP, MSPF)
uc.reg_write(UC_ARM_REG_LR, RET | 1)
wt = Watch(count_instr=False)
try:
    uc.emu_start(e.sym["fault_record"] | 1, RET, count=8_000_000)
    err = None
except UcError as ex:
    err = str(ex)
wt.done()
rec = struct.unpack("<10I", uc.mem_read(FAULT, 40))
low_sp = uc.reg_read(UC_ARM_REG_SP)
check(f"a fault in an interrupt (frame on the main stack, EXC_RETURN fffffff1): record, screen, hold; the handler's own "
      f"stack stays below the frame ({MSPF - low_sp} bytes used) and the frame is intact",
      err is None and rec[:4] == (FLT1, 0x08046A20, 0x08046A11, 0x0100002F) and rec[8:] == (0xFFFFFFF1, MSPF)
      and decode(read_screen(uc, FB1)) == list(rec) and not wt.aircr and bytes(uc.mem_read(MSPF, 32)) == frame_before
      and MSPF - 0x100 < low_sp <= MSPF, (err, [hex(x) for x in rec], hex(low_sp)))

# The watchdog's record (2.9): beside the PC and the ages, where the disk and GUI tasks sleep and what they wait on, and
# the USB host's state. Their stacks are made here by stock's own PendSV (0x08088054, on a Cortex-M7 core).
RD32 = lambda u, a: struct.unpack("<I", u.mem_read(a, 4))[0]
DISK_T, GUI_T, USB_STATE, SUP = 0x2401DE20, 0x24019550, 0x24009CFC, 0x2400A584
m7 = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
m7.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
for a, n in ((0x08000000, 0x200000), (0x24000000, 0x80000), (0x20000000, 0x20000), (0xE0000000, 0x100000)):
    m7.mem_map(a, n)
m7.mem_write(0x08040000, img)
m7.mem_write(0xE000ED88, struct.pack("<I", 0xF << 20))                    # CPACR: the FPU on, as stock's reset leaves it
saved = next(a for a in range(0x08088054, 0x080880B0, 2) if img[a - 0x08040000:a - 0x08040000 + 2] == b"\x10\x60")


def asleep(tcb, stack, fp, pc, lr, wait):
    """Stock's PendSV saves a task that runs at pc: -> its saved SP; the TCB and stack copied into the rig's RAM."""
    f = stack + 0x1F00 - (0x68 if fp else 0x20)
    m7.mem_write(f, struct.pack("<8I", 1, 2, 3, 4, 5, lr, pc, 0x61000000))
    m7.mem_write(tcb, bytes(0x60))
    m7.mem_write(tcb + 0x28, struct.pack("<I", wait))
    m7.mem_write(0x2401F2A8, struct.pack("<I", tcb))
    m7.reg_write(UC_ARM_REG_PSP, f)
    m7.reg_write(UC_ARM_REG_MSP, 0x2001F000)
    m7.reg_write(UC_ARM_REG_SP, 0x2001F000)
    m7.reg_write(UC_ARM_REG_LR, 0xFFFFFFED if fp else 0xFFFFFFFD)
    for k, r in enumerate((UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                           UC_ARM_REG_R10, UC_ARM_REG_R11)):
        m7.reg_write(r, 0xB4B40004 + k)
    m7.emu_start(0x08088055, saved + 2, count=60)
    sp = RD32(m7, tcb)
    uc.mem_write(tcb, bytes(m7.mem_read(tcb, 0x60)))
    uc.mem_write(sp, bytes(m7.mem_read(sp, f + 0x20 - sp)))
    return sp


for title, fpd, fpg, wd, wg, bad in (
        ("both ready, never given the processor (the USB thread's freeze)", 0, 0, 0, 0, 0),
        ("the disk waits on a queue, with FPU registers saved", 1, 0, 0x2400A2B4, 0, 0),
        ("the GUI waits on a queue, with FPU registers saved", 0, 1, 0, 0x2401F2F4, 0),
        ("both ready, both with FPU registers", 1, 1, 0, 0, 0),
        ("a TCB with a saved SP outside the tasks' RAM", 1, 1, 0, 0, 1)):
    d = asleep(DISK_T, 0x2401BE18, fpd, 0x08045A10, 0x08045A01, wd)
    g = asleep(GUI_T, 0x24017548, fpg, 0x0809EB00, 0x0809EA01, wg)
    if bad:
        d = 0x90000124
        uc.mem_write(DISK_T, struct.pack("<I", d))
    uc.mem_write(0x24002E70, struct.pack("<3I", DISK_T, 0x2401BDB8, GUI_T))
    uc.mem_write(SUP, struct.pack("<3I", 100_418, 100_429, 104_291))
    uc.mem_write(USB_STATE, struct.pack("<I", 0x00020101))
    uc.mem_write(FRAME, struct.pack("<8I", 1, 2, 3, 4, 5, 0x080A5071, 0x08098E72, 0x8900002F))
    uc.mem_write(WWDG_CR, struct.pack("<3I", 0x41, 0x387F | 1 << 9, 1))
    uc.mem_write(BOOT, struct.pack("<4I", 0x31544F42, 0x10000000, 7, 8))
    wt = Watch(count_instr=False)
    err = run_hold("wdg_record", FRAME, 0xFFFFFFFD)
    wt.done()
    rec = struct.unpack("<12I", uc.mem_read(WDG, 48))
    disk_rows = (d, d >> 19) if bad else (0x08045A10, wd or 0x08045A01)
    check(f"wdg_record, {title}: WDG1, the spinning PC, LR, exception 2f and the two ages (f21, f16), where each task sleeps "
          "and its queue or LR, the USB state, RCC_RSR - shown on both layers, held, fed; the boot record's next words kept",
          err is None and rec == (WDG1, 0x08098E72, 0x080A5071, 0x2FF21F16) + disk_rows + (
              0x0809EB00, wg or 0x0809EA01, 0x00020101, 0x10000000, 7, 8)
          and [decode(read_screen(uc, fb)) for fb in (FB1, FB2)] == [list(rec[:10])] * 2 and not wt.aircr
          and wt.feeds and wt.feeds[0][1] == 0xFF, (err, [hex(x) for x in rec]))

# diag_snap then diag_restart (DIAG_RESTART=1 builds only): the decision's state survives the rescan
if not DR:
    info("diag_snap / diag_restart: not in this build (DIAG_RESTART=0, as shipped): their checks skipped; D6 proves "
         "the loader's restart draws nothing")
else:
    uc.mem_write(B2CHK, b"\x16")                          # not paired (2), looked (4), the file this image's (1 << 4)
    uc.mem_write(0x388003C8, struct.pack("<3I", 0x4E435332, 0x1234ABCD, 1))   # mark "2SCN", tries id, tries 1
    uc.mem_write(0x52002110, struct.pack("<I", 0x04000000))                    # FLASH_SR2: DBECCERR
    uc.mem_write(BOOT, struct.pack("<4I", 0x31544F42, 0x01000000, 41, 0))      # SFTRSTF, 41 boots
    e.call("diag_snap")
    uc.mem_write(B2CHK, b"\x15")                          # the rescan: paired
    uc.mem_write(0x388003C8, struct.pack("<I", 0))        # ... the mark down
    uc.mem_write(0x52002110, struct.pack("<I", 0))        # ... the flags clear
    e.primask = 0
    uc.mem_write(DWT_CYC, struct.pack("<I", 5))
    hk = uc.hook_add(UC_HOOK_MEM_READ, dwt_tick, begin=DWT_CYC, end=DWT_CYC + 3)
    wt = Watch(count_instr=False)
    uc.reg_write(UC_ARM_REG_SP, 0x2407F000)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start(e.sym["diag_restart"] | 1, RET, count=40_000_000)
    wt.done()
    uc.hook_del(hk)
    rec = struct.unpack("<10I", uc.mem_read(DREC, 40))
    want = (BBBB, 0, 0x1234ABCD, 1, 0x16, 0x4E435332, 0x04000000, RET | 1, 0x01000000, 41)
    check("diag_restart's screen: bbbbbbbb, the mark / tries words now, b2chk / the mark / FLASH_SR2 as the loader decided "
          "(diag_snap), its caller, RCC_RSR, the boot count", rec == want, [hex(x) for x in rec])
    check("... drawn with interrupts already off, on both layers, then returns (to restart(), which resets) after ~8 s",
          wt.primask_at_first_fb == 1 and [decode(read_screen(uc, fb)) for fb in (FB1, FB2)] == [list(want)] * 2
          and uc.reg_read(UC_ARM_REG_PC) == RET and not wt.aircr, (wt.primask_at_first_fb, hex(uc.reg_read(UC_ARM_REG_PC))))
check("its rows live in backup SRAM's free hole only: 0x388003c4..0x388003eb, below comp.c at 0x38800400",
      DREC + 40 <= 0x38800400 and DREC + 4 == 0x388003C8)

# ------------------------------------------------------------------------------------------------ D. the whole firmware
import fwrig  # noqa: E402

VEC_HARDFAULT = struct.unpack_from("<I", img, 0x0C)[0]
VEC_WWDG = struct.unpack_from("<I", img, 0x40)[0]
MSP_TOP = 0x20020000


def stand_in_mrs(sim, handler):
    """fault_handler / wdg_handler pick the frame with `mrs r0, msp / psp`, which this A-profile core does not have:
    at their `ite`, the same choice is made here (EXC_RETURN bit 2: the task's stack, else the main stack)."""
    base = sim.e.sym[handler]
    want = bytes.fromhex("1ef0040f0cbfeff30880eff30980")      # tst lr,#4; ite eq; mrseq r0,msp; mrsne r0,psp
    assert bytes(sim.uc.mem_read(base, len(want))) == want, handler

    def op():
        lr = sim.uc.reg_read(UC_ARM_REG_LR)
        sim.uc.reg_write(UC_ARM_REG_R0, sim.psp if lr & 4 else sim.msp_frame)
        sim.uc.reg_write(UC_ARM_REG_R1, lr)
        sim.uc.reg_write(UC_ARM_REG_PC, (base + 16) | 1)    # past `mov r1, lr`, at the branch to the recorder
    sim.e.stubs[base] = op


def enter(sim, vector, exc_return, cfsr=0, hfsr=0, bfar=0, fp=False):
    """The core's exception entry, from the instruction about to run: the 8-word frame (26 with the FP space) pushed
    on the current stack, the fault registers set, LR = EXC_RETURN, the handler on the main stack."""
    uc_ = sim.uc
    pc = uc_.reg_read(UC_ARM_REG_PC)
    sp = uc_.reg_read(UC_ARM_REG_SP)
    words = 26 if fp else 8
    frame = (sp - 4 * words) & ~7
    regs = [uc_.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
    uc_.mem_write(frame, struct.pack("<8I", *regs, uc_.reg_read(UC_ARM_REG_R12), uc_.reg_read(UC_ARM_REG_LR),
                                     pc & ~1, 0x01000000))
    sim.psp = frame
    sim.msp_frame = frame
    uc_.mem_write(0xE000ED28, struct.pack("<2I", cfsr, hfsr))
    uc_.mem_write(0xE000ED38, struct.pack("<I", bfar))
    if exc_return & 4:
        uc_.reg_write(UC_ARM_REG_SP, MSP_TOP - 0x100)       # thread mode on the task's stack: the handler on MSP
    else:
        uc_.reg_write(UC_ARM_REG_SP, frame)
    uc_.reg_write(UC_ARM_REG_LR, exc_return)
    uc_.reg_write(UC_ARM_REG_PC, vector)
    return pc & ~1, frame


class Scenario:
    def __init__(self, b2live=True, files=None):
        self.sim = fwrig.Sim(fwrig.IMAGE, b2live=b2live, files=files)
        self.sim.psp = self.sim.msp_frame = 0
        s = self.sim
        stand_in_mrs(s, "fault_handler")
        stand_in_mrs(s, "wdg_handler")
        self.entered = {k: 0 for k in ("diag_draw", "diag_screen", "diag_restart", "diag_snap", "fault_record",
                                       "wdg_record") if k in s.e.sym}
        for k in self.entered:
            s.uc.hook_add(UC_HOOK_CODE, lambda *_, k=k: self.entered.__setitem__(k, self.entered[k] + 1),
                          begin=s.e.sym[k], end=s.e.sym[k])
        if not DR:                                     # not linked (DIAG_RESTART=0): never entered
            self.entered.update(diag_restart=0, diag_snap=0)
        self.aircr, self.feeds_after = [], 0
        s.uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _a, _ad, _s, v, _x: self.aircr.append(v & 0xFFFFFFFF),
                      begin=AIRCR, end=AIRCR + 3)
        self.armed = None
        self.hit = None
        self.after_draw = 0

        def after_bl_draw(*_):
            self.after_draw += 1
            if self.after_draw >= 1:
                s.uc.emu_stop()
        # diag_screen: the instruction after its first `bl diag_draw` - one picture done, the hold under way
        scr = s.e.sym["diag_screen"]
        code = bytes(s.uc.mem_read(scr, 0x20))
        self.after_bl = scr + next(i + 4 for i in range(0, 0x1C, 2) if code[i + 1] & 0xF8 == 0xF0
                                   and code[i + 3] & 0xD0 == 0xD0)
        s.uc.hook_add(UC_HOOK_CODE, after_bl_draw, begin=self.after_bl, end=self.after_bl)

    def arm(self, lo, hi, fn):
        """At the first instruction run in [lo, hi), call fn (which enters an exception)."""
        s = self.sim

        def hook(_uc, addr, _size, _u):
            if self.armed is not None and self.hit is None:
                self.hit = addr
                uc_ = s.uc
                h = self.armed
                self.armed = None
                uc_.hook_del(h)
                fn(addr)
        self.armed = s.uc.hook_add(UC_HOOK_CODE, hook, begin=lo, end=hi - 1)

    def screen(self):
        return [decode(read_screen(self.sim.uc, self.sim.e.r32(LTDC_L1 + 0x80 * n + 0x28) & 0xFFFFFFFF))
                for n in (0, 1)]


B2_LO, B2_HI = 0x08100000, 0x081C0000

# D1: a normal paired boot - nothing of the screen runs; the effects are live
payload = open("out/bank2.bin", "rb").read()
sc = Scenario(files={"BBEXTRA.BIN": payload})
s = sc.sim
s.uc.mem_write(0x240021A4 + 0x15, b"\x01")             # stock's "the card's root opened": the loader looks
ok = s.ok and all(s.step() for _ in range(40))
_, live = s.call(s.e.sym["b2_live"], on="audio")
fbs0 = [bytes(s.uc.mem_read(s.e.r32(LTDC_L1 + 0x80 * n + 0x28) & 0xFFFFFFFF, W * H * 2)) for n in (0, 1)]
check(f"FIRMWARE - a normal boot, its own payload in bank 2 and on the card: boots, 40 steps, paired (b2_live {live}); "
      f"no diag_draw, diag_screen or diag_restart, no record written, no reset (diag_snap ran {sc.entered['diag_snap']}x:"
      " the loader's one look, three words of backup SRAM, DIAG_RESTART=1 only)", ok and live == 1
      and sc.entered["diag_snap"] == (1 if DR else 0)
      and sc.entered["diag_draw"] == 0
      and sc.entered["diag_screen"] == 0 and sc.entered["diag_restart"] == 0 and sc.entered["fault_record"] == 0
      and sc.entered["wdg_record"] == 0 and not sc.aircr, (ok, live, sc.entered, s.b.crashes[:2]))
check("... and neither layer holds the screen's picture", all(decode(np.frombuffer(f, dtype="<u2").reshape(H, W))
                                                               is None for f in fbs0))

# D2: a fault in bank 2 code on the screen task
gui_b2 = []
hk = s.uc.hook_add(UC_HOOK_CODE, lambda _u, a, _s, _x: gui_b2.append(a) if not gui_b2 else None, begin=B2_LO,
                   end=B2_HI - 1)
s.gui_frame()
s.uc.hook_del(hk)
check(f"the screen task runs bank 2 code in a frame (first at {gui_b2[0]:#x})" if gui_b2 else
      "the screen task runs bank 2 code in a frame", bool(gui_b2))
sc.arm(B2_LO, B2_HI, lambda a: enter(s, VEC_HARDFAULT, 0xFFFFFFFD, cfsr=0x8200, hfsr=0x40000000, bfar=0x0811ABC0))
s._resume("gui", 60_000_000)
rec = struct.unpack("<10I", s.uc.mem_read(FAULT, 40))
shown = sc.screen()
check(f"FIRMWARE - a bus fault injected at the screen task's first bank 2 instruction ({sc.hit:#x}): FLT1 with that "
      "PC, CFSR 8200, HFSR FORCED, BFAR, EXC_RETURN fffffffd, drawn on both layers, held: no reset",
      sc.hit is not None and rec[0] == FLT1 and rec[1] == sc.hit and rec[4:8] == (0x8200, 0x40000000, 0, 0x0811ABC0)
      and rec[8] == 0xFFFFFFFD and shown == [list(rec)] * 2 and not sc.aircr and sc.after_draw >= 1,
      ([hex(x) for x in rec], shown[0], sc.aircr, s.b.crashes[-1:]))

# D3: a fault in bank 2 code on the audio task (FP context: the extended frame, EXC_RETURN ffffffed)
sc = Scenario()
s = sc.sim
s.step()
aud_b2 = []
hk = s.uc.hook_add(UC_HOOK_CODE, lambda _u, a, _s, _x: aud_b2.append(a) if not aud_b2 else None, begin=B2_LO,
                   end=B2_HI - 1)
s.audio_block()
s.uc.hook_del(hk)
check(f"the audio task runs bank 2 code in a block (first at {aud_b2[0]:#x})" if aud_b2 else
      "the audio task runs bank 2 code in a block", bool(aud_b2))
sc.arm(B2_LO, B2_HI, lambda a: enter(s, VEC_HARDFAULT, 0xFFFFFFED, cfsr=0x01000000, hfsr=0x40000000, fp=True))
try:
    s.b.run(fwrig.BLOCK, RET, s.audio_sp - 0x40, 60_000_000, "audio", (fwrig.ENGINE, fwrig.AUD_OUT, fwrig.AUD_OUT2, 0x200))
except Exception:
    pass
rec = struct.unpack("<10I", s.uc.mem_read(FAULT, 40))
shown = sc.screen()
check(f"FIRMWARE - a usage fault (unaligned) injected at the audio task's first bank 2 instruction ({sc.hit:#x}): FLT1 "
      "with that PC, CFSR 01000000, EXC_RETURN ffffffed, the frame on the task's stack, drawn, held, no reset",
      sc.hit is not None and rec[0] == FLT1 and rec[1] == sc.hit and rec[4] == 0x01000000 and rec[8] == 0xFFFFFFED
      and rec[9] == s.psp and shown == [list(rec)] * 2 and not sc.aircr and sc.after_draw >= 1,
      ([hex(x) for x in rec], shown[0], sc.aircr))

# D4: a fault inside the 16-pass pairing scan (an uncorrectable flash word: a precise bus fault on its read)
sc = Scenario()
s = sc.sim
s.step()
dis = subprocess.run(["arm-none-eabi-objdump", "-d", "--disassemble=b2_paired", ELF], capture_output=True,
                     text=True).stdout
scan_ld = next(int(l.split(":")[0], 16) for l in dis.splitlines() if "ldr.w" in l and "], #32" in l)
s.uc.mem_write(B2CHK, b"\x00")                        # no verdict yet: the next b2_live scans
nth = {"n": 0}


def at_scan(_uc, addr, _s, _u):
    nth["n"] += 1
    if nth["n"] == 3000:                               # some way into the first pass
        bad = s.uc.reg_read(UC_ARM_REG_R3)
        enter(s, VEC_HARDFAULT, 0xFFFFFFFD, cfsr=0x8200, hfsr=0x40000000, bfar=bad)
        sc.hit = (addr, bad)


s.uc.hook_add(UC_HOOK_CODE, at_scan, begin=scan_ld, end=scan_ld)
s.call(s.e.sym["b2_live"], on="audio", count=60_000_000)
rec = struct.unpack("<10I", s.uc.mem_read(FAULT, 40))
mark = struct.unpack("<I", s.uc.mem_read(0x388003C8, 4))[0]
check(f"FIRMWARE - a bus fault inside the pairing scan's read ({scan_ld:#x}, word {sc.hit[1] if sc.hit else 0:#x}): "
      "FLT1, PC = the scan's load, BFAR = the word, drawn, held; the scan's mark stays up (2SCN) for the next boot",
      sc.hit is not None and rec[0] == FLT1 and rec[1] == scan_ld and rec[7] == sc.hit[1]
      and sc.screen() == [list(rec)] * 2 and mark == 0x4E435332 and not sc.aircr, ([hex(x) for x in rec], hex(mark)))

# D5: a forced watchdog early wakeup in the middle of a screen task frame
sc = Scenario()
s = sc.sim
s.step()
s.uc.mem_write(WWDG_CR, struct.pack("<3I", 0x40, 0x387F | 1 << 9, 1))
cnt = {"n": 0, "hk": None}


def mid_frame(_uc, addr, _s, _u):
    cnt["n"] += 1
    if cnt["n"] == 2_000 and sc.hit is None:
        sc.hit = addr
        s.uc.hook_del(cnt["hk"])
        enter(s, VEC_WWDG, 0xFFFFFFFD)


cnt["hk"] = s.uc.hook_add(UC_HOOK_CODE, mid_frame, begin=0x08040000, end=0x081BFFFF)
s._resume("gui", 60_000_000)
rec = struct.unpack("<10I", s.uc.mem_read(WDG, 40))
check(f"FIRMWARE - the window watchdog's early wakeup forced 2,000 instructions into a screen task frame (3,700 long) "
      f"({sc.hit:#x}): WDG1 with that PC, both tasks' rows, drawn on both layers, held - the dog fed, no reset"
      if sc.hit else "FIRMWARE - the watchdog's early wakeup", sc.hit is not None and rec[0] == WDG1
      and rec[1] == sc.hit and sc.screen() == [list(rec)] * 2 and not sc.aircr
      and struct.unpack("<I", s.uc.mem_read(WWDG_CR, 4))[0] == 0xFF, ([hex(x) for x in rec], sc.aircr))

# D6: the card loader's first write (bank 2 erased, BBEXTRA.BIN on the card). Shipped: no screen, the reset at once,
# as before the screen existed. DIAG_RESTART=1: bbbbbbbb, ~8 s, then the reset
sc = Scenario(b2live=False, files={"BBEXTRA.BIN": payload})
s = sc.sim
s.uc.mem_write(0x240021A4 + 0x15, b"\x01")             # stock's "the card's root opened"
fl = {"k1": False}


def flash_regs(_u, _a, addr, _s, value, _x):
    """Bank 2's controller as far as the loader needs it (test_b2load.py has the full model): the key sequence opens
    CR2's lock, LOCK closes it, SER + START erases a sector (0-5 only)."""
    value &= 0xFFFFFFFF
    if addr == 0x52002104:
        if value == 0x45670123:
            fl["k1"] = True
        elif value == 0xCDEF89AB and fl["k1"]:
            s.uc.mem_write(0x5200210C, struct.pack("<I", 0x30))
        else:
            fl["k1"] = False
    elif addr == 0x5200210C and value & 4 and value & 0x80:
        n = (value >> 8) & 7
        assert n <= 5, f"erase of sector {n}"
        s.uc.mem_write(B2_LO + n * 0x20000, b"\xff" * 0x20000)


s.uc.hook_add(UC_HOOK_MEM_WRITE, flash_regs, begin=0x52002104, end=0x5200210F)
reset_at, hold_seen = [], {"t0": None, "last": None}


def dwt_fw(_uc, _a, addr, _s, _v, _u):
    if sc.entered["diag_restart"]:
        v = struct.unpack("<I", s.uc.mem_read(DWT_CYC, 4))[0]
        if hold_seen["t0"] is None:
            hold_seen["t0"] = v
        v = (v + STEP) & 0xFFFFFFFF
        hold_seen["last"] = v
        s.uc.mem_write(DWT_CYC, struct.pack("<I", v))


s.uc.hook_add(UC_HOOK_MEM_READ, dwt_fw, begin=DWT_CYC, end=DWT_CYC + 3)
s.uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _a, _ad, _s, v, _x: (setattr(sc, "reset_pc", _u.reg_read(UC_ARM_REG_PC)),
    reset_at.append(
    ((hold_seen["last"] or 0) - (hold_seen["t0"] or 0)) & 0xFFFFFFFF), s.uc.emu_stop()), begin=AIRCR, end=AIRCR + 3)
sc.after_draw = -10 ** 9                               # let the hold run to its end this time
steps = 0
while not reset_at and steps < 12:
    s.audio_block()
    s.disk_step(400_000_000)
    steps += 1
rec = struct.unpack("<10I", s.uc.mem_read(DREC, 40))
b2_poll = s.e.sym["b2_load_poll"]
if DR:
    check(f"FIRMWARE - the loader's first write: after it, bbbbbbbb on both layers (b2chk {rec[4]:#04x} then: not paired, "
          f"looked, the file this image's; tries {rec[3]}; the caller {rec[7]:#x} inside b2_load_poll), interrupts off",
          reset_at and rec[0] == BBBB and rec[3] == 1 and rec[4] == 0x16 and b2_poll < rec[7] < b2_poll + 0x200
          and sc.screen() == [list(rec)] * 2 and s.e.primask == 1, ([hex(x) for x in rec], steps, s.b.crashes[-1:]))
    check(f"... and SYSRESETREQ only after the hold: {reset_at[0] if reset_at else 0:,} cycles counted (>= 3.2e9) - "
          "every restart leaves its photo", reset_at and reset_at[0] >= HOLD and sc.aircr == [0x05FA0004]
          and bytes(s.uc.mem_read(B2_LO, len(payload))) == payload, (reset_at, sc.aircr))

else:
    check("FIRMWARE - the loader's first write (shipped, DIAG_RESTART=0): the payload written, then SYSRESETREQ at once "
          "- no diag_draw / diag_screen ran (so no hold: the hold is diag_screen's), no bbbbbbbb record, neither layer "
          f"holds a record picture; {steps} step(s)",
          reset_at and sc.aircr == [0x05FA0004] and bytes(s.uc.mem_read(B2_LO, len(payload))) == payload
          and sc.entered["diag_draw"] == 0 and sc.entered["diag_screen"] == 0 and rec[0] != BBBB
          and sc.screen() == [None, None], (reset_at, sc.aircr, sc.entered, hex(rec[0]), steps))
    check("... the reset is asked from inside b2_load_poll (restart() is the dsb and the AIRCR write, nothing first)",
          reset_at and b2_poll <= sc.reset_pc < b2_poll + 0x600, hex(getattr(sc, "reset_pc", 0)))

# D7: no BBEXTRA.BIN and nothing in bank 2: unpaired, no write, no screen, no reset
sc = Scenario(b2live=False, files={})
s = sc.sim
s.uc.mem_write(0x240021A4 + 0x15, b"\x01")
ok = s.ok and all(s.step() for _ in range(30))
_, live = s.call(s.e.sym["b2_live"], on="audio")
check("FIRMWARE - no BBEXTRA.BIN, bank 2 empty: boots and runs 30 steps unpaired (b2_live 0), the loader finds no "
      "file, nothing is drawn and nothing resets", ok and live == 0 and sc.entered["diag_draw"] == 0
      and sc.entered["diag_restart"] == 0 and not sc.aircr and (s.uc.mem_read(B2CHK, 1)[0] >> 4) & 3 == 2,
      (ok, live, sc.entered, hex(s.uc.mem_read(B2CHK, 1)[0]), s.b.crashes[:2]))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
