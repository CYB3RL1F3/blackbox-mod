"""The per-file compiler flags (src/link/cflags.list, 2.8) and the one it was made for: src/stretch/pitch_dsp.c at -O2.

 1 the flags are part of the id both banks carry (build.sh B2_ID): any change to a line of cflags.list gives another id. A
   flag changes bank 2's code without changing a source: until 2.7 two such builds had one id (their sums differed, which the
   pairing check uses too)
 2 build.sh takes a file's own flags from that list and from nowhere else, and this build's objects are the ones they give
 3 pair_read (a stereo sample off its root note, both channels in one pass) costs what -O2 makes it cost: model cycles a
   frame (fails on 2.7's -Os). That its output is stock's bit for bit: test_pitchpair.py
NOT covered by the id: build.sh's common CFLAGS, headers. NOT checked here: the unit's cycles (tools/cycles.py is a model)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import shutil
import struct
import subprocess
import tempfile

sys.path.insert(0, "tools")
import cycles
import fwrig
from emu import Emu
from unicorn import UC_HOOK_BLOCK
from unicorn.arm_const import UC_ARM_REG_S0

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    fails += not ok


BUILD = open("build.sh").read()
HAVE = os.path.exists("src/link/cflags.list")
LIST = open("src/link/cflags.list").read() if HAVE else ""
FLAGS = {l.split()[0]: l.split()[1:] for l in LIST.splitlines() if l.strip() and not l.startswith("#")}

# ---- 1: the id
id_lines = [l for l in BUILD.splitlines() if l.startswith(("BANK2_SRCS=", "B2_ID="))]
script = "\n".join(id_lines) + "\necho \"$B2_ID\"\necho \"$BANK2_SRCS\"\n"
with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree("src", os.path.join(tmp, "src"))
    p = os.path.join(tmp, "src", "link", "cflags.list")

    def b2_id(text):
        if text is not None:
            open(p, "w").write(text)
        r = subprocess.run(["sh", "-c", script], cwd=tmp, capture_output=True, text=True, check=True)
        assert not r.stderr, r.stderr
        out = r.stdout.splitlines()
        return int(out[0], 16), out[1].split()

    now, srcs = b2_id(None)
    inside = struct.unpack_from("<I", open("out/bank2.bin", "rb").read(), 4)[0]
    same = [] if HAVE else ["no src/link/cflags.list"]
    for f, fl in FLAGS.items():
        line = next(l for l in LIST.splitlines() if l.split()[:1] == [f])
        for k, new in enumerate((f"{f} {' '.join(fl[1:])}", f"{line} -O3", "#" + line, "")):
            if b2_id(LIST.replace(line, new))[0] == now:
                same.append((f, k))
    if HAVE and b2_id(LIST + "gran_b2 -O2\n")[0] == now:
        same.append("a file added")
    check(f"1: this build's id ({now:#010x}) is another one with any line of cflags.list changed, taken out or added, and it "
          "is the payload's", now == inside and not same, (hex(inside), same))

# ---- 2: build.sh and the objects
for f in FLAGS:
    check(f"2: src/link/cflags.list's {f} is a bank-2 source: its flags matter to the id", paths.is_source(f + ".c") and f in srcs)
opt = [l.strip() for l in BUILD.splitlines() if re.search(r"\bOPT=", l)]
common = re.search(r'^CFLAGS="([^"]*)"', BUILD, re.M).group(1)
check("2: build.sh's loop over src/*/*.c takes a file's flags from the list, and -ffunction-sections for src/b2/itcm.list's; it has "
      "no other", len(opt) == 2 and "src/link/cflags.list" in opt[0] and opt[1].endswith('OPT="$OPT -ffunction-sections";; esac   # fast code '
      '(src/b2/itcm.list)') and len(re.findall(r"-O[0-3s]\b", BUILD)) == 3, opt)      # CFLAGS's, and Munchi's two files'


def text(obj):
    with tempfile.NamedTemporaryFile() as t:
        subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", "-j", ".text", obj, t.name], check=True)
        return open(t.name, "rb").read()


for f, fl in FLAGS.items():
    with tempfile.TemporaryDirectory() as d:
        flags = [x.replace("$B2_ID", f"{now:#010x}").replace("${B2LOAD_WRITE:-1}", "1") for x in common.split()]
        objs = []
        for extra in (fl, []):
            subprocess.run(["arm-none-eabi-gcc", *flags, *extra, "-c", "-o", f"{d}/a.o", paths.source(f + ".c")], check=True)
            objs.append(text(f"{d}/a.o"))
        check(f"... {f} in this build is what {' '.join(fl)} gives, and without them it is other code",
              text(f"out/obj/{f}.o") == objs[0] != objs[1])

# ---- 3: pair_read's cost
e = Emu(fwrig.IMAGE, "out/cave.elf")
uc = e.uc
FR, SRCL, SRCR, DL, DR, NP, PAD = 0x24070000, 0x24071000, 0x24074000, 0x24077000, 0x24077400, 0x24077800, 0x24060000
e.w32(0x2405FFF4, PAD)                                             # PARK->pad
static, spent = cycles.Static(uc), [0.0]
BR = {"cond": cycles.BR_TAKEN + cycles.BR_MISP, "jmp": cycles.BR_TAKEN, "ret": cycles.BR_RET, "call": cycles.BR_TAKEN}


def on_block(u, a, sz, _):
    c = static.get(a, sz)
    spent[0] += c[0] + BR.get(c[2], 0.0)


uc.hook_add(UC_HOOK_BLOCK, on_block)
got = {}
for hq in (0, 1):
    e.w32(PAD + 0x578, hq)
    for rate in (2 ** (7 / 12), 2 ** (-5 / 12)):
        for s_ in (SRCL, SRCR):
            uc.mem_write(s_, struct.pack("<600f", *(((k * 7919) % 1009) / 1009 - .5 for k in range(600))))
        uc.mem_write(FR, bytes(0x70))
        for o, v in ((0, FR + 0x34), (4, DL), (8, 128), (0x24, SRCR), (0x2C, DR)):
            e.w32(FR + o, v)
        uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", rate))[0])
        spent[0] = 0.0
        e.call("pair_read", SRCL, 2, NP, FR, count=2_000_000)
        got[(("Normal", "HighQ")[hq], "up" if rate > 1 else "down")] = round(spent[0] / 128, 2)
# 2.7 (-Os): 74.3, 67.4, 119.3, 100.7; at -O2: 46.7, 41.9, 113.7, 96.4
CEIL = {("Normal", "up"): 52, ("Normal", "down"): 47, ("HighQ", "up"): 117, ("HighQ", "down"): 99}
print(f"  (pair_read, model cycles a frame, a fifth up and a fourth down: {got})")
check(f"3: pair_read's model cycles a frame: {', '.join(f'{k[0]} {k[1]} {got[k]} <= {CEIL[k]}' for k in CEIL)}",
      all(got[k] <= CEIL[k] for k in CEIL), got)
print(f"{fails} failed")
sys.exit(1 if fails else 0)
