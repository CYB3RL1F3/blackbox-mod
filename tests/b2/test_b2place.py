"""Where bank 2's busiest functions sit in the core's instruction cache (2.10: b2place.list, b2place.py, build.sh). Code moved,
none changed: this build is held against the same sources built with an empty list.

 1 THE LIST: every line names a bank-2 source and a place 0..255, each function once, and every one is in this build
 2 THE LINK: each sits at its place, on a line of its own; the header is first, every code and constant section of every bank-2 object
   is in the payload once, on its own alignment, none over another; no veneer; at least 100 B free under B2_LIMIT
 3 THE PAIR: the payload's length and sum are right, and bank 1 (in the image) expects that sum and that id
 4 THE COMPILER: for the objects compiled with a section per function it gives the same assembly as without, but for the .section lines
 5 LATER EDITS: a name that is not in the build is told in the build's output and the others are placed; functions of other sizes
   (gran_b2 and smash at -O2) are still at their places after the link
 6 THE SOUND: a scene (4 Oscillator pads and 8 samples through the filters, FX1..FX4) on both images: the same bytes, the same note
   starts and the same number of instructions, block by block (NOPs left out: a loop that starts on 8 bytes has none or one before it), and fewer instruction-cache misses (16 KB, 2 ways, 32 B lines). Without
   BBEXTRA (bank 2 erased): the same bytes and instructions again, none of them in bank 2
NOT seen: cycles (the misses are counted, not timed); the unit's own replacement rule (LRU here).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess

TOOLS = os.path.expanduser("~/.local/arm-gnu-toolchain-15.2.rel1-darwin-arm64-arm-none-eabi/bin")
if not shutil.which("arm-none-eabi-gcc"):
    os.environ["PATH"] = TOOLS + os.pathsep + os.environ["PATH"]
SETS = "solo slice duck chord cond filter cpu od comp seqfix fx2 munchi master fault cave".split()
B2, B2_END = 0x08100000, 0x081C0000


# ---------------------------------------------------------------------------------------------------- the scene, in a built tree
def scene(b2live):
    import numpy as np
    import fwrig
    from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
    from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
    boot = fwrig.Boot.boot

    def fz(self):                                          # the unit's float mode (its reset handler, 0x080403e4)
        self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x03000000)
        return boot(self)
    fwrig.Boot.boot = fz
    s = fwrig.Sim(fwrig.IMAGE, b2live, {f"s{k}.wav": fwrig.wav16(48000 * 4, 2, 48000, k + 1) for k in range(8)})
    assert s.ok, s.b.crashes
    e, uc = s.e, s.uc
    s.settle(5)
    x = s.save_project()[2].decode()
    for k in range(12):
        m = re.search(rf'<cell row="{k >> 2}" column="{k & 3}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        prm = m[2]
        for n, v in (("dualfilcutoff", (-250, 200, -100, 300)[k & 3]), ("res", 400 + 20 * k), ("lfo2rate", 7), ("fx1send", 300), ("fx2send", 40 * k),
                     ("polymode", 2), ("overdrive", 300 * (k % 3 == 0))):
            prm, hit = re.subn(rf'\b{n}="[^"]*"', f'{n}="{v}"', prm)
            assert hit == 1, n
        head = (f'filename="" type="samtempl">\n{m[1]}<params oscshape="{k}" oscfm="{200 * k}" ' if k < 4 else
                f'filename="\\\\Kit\\\\s{k - 4}.wav" type="sample">\n{m[1]}<params ')
        x = x.replace(m[0], f'<cell row="{k >> 2}" column="{k & 3}" layer="0" {head}{prm}/>\n{m[1]}<modsource dest="dualfilcutoff" src="lfo2" '
                            'slot="0" amount="500"/>\n')
    for row, ps in (("3", 'fx3bits="8" fx3crush="500" '), ("4", 'fx4depth="600" fx4feedback="500" ')):
        a = f'<cell row="{row}" layer="3" type="null">\n            <params/>'
        assert a in x
        x = x.replace(a, a[:-2] + " " + ps + " ".join(f'fx34s{q}="400"' for q in range(1, 13)) + "/>")
    assert s.request_load(x.encode())[0]
    for _ in range(110):
        assert s.step(), s.b.crashes[-3:]
    notes, md, size, now = [], Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}, dict(n=0, miss=0, b2=0)
    tag = [[-1, -1] for _ in range(256)]
    uc.hook_add(UC_HOOK_CODE, lambda u, *_: notes.append([u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]),
                begin=0x0805F460, end=0x0805F460)

    def ran(u, a, sz, _):
        if not s.b.stage.startswith("audio"):
            return
        n = size.get((a, sz))
        if n is None:
            n = size[a, sz] = sum(1 for i in md.disasm_lite(bytes(u.mem_read(a, sz)), a) if not i[2].startswith("nop"))
        now["n"] += n
        now["b2"] += a >= B2
        for ln in range(a >> 5, (a + sz - 1 >> 5) + 1):
            t = tag[ln & 255]
            if t[0] != ln:
                now["miss"] += t[1] != ln
                t[0], t[1] = ln, t[0]
    uc.hook_add(UC_HOOK_BLOCK, ran)
    uc.ctl_flush_tb()
    for k in range(12):
        s.pad_msg(0x42, k >> 2, k & 3, 48 + 3 * k, 100)
        if k < 4:
            s.pad_msg(0x42, k >> 2, k & 3, 55 + 3 * k, 90)
    rows, peak = [], 0
    for b in range(48):
        now.update(n=0, miss=0, b2=0)
        assert s.audio_block(), s.b.crashes[-3:]
        o = s.out()
        peak = max(peak, int(np.abs(np.frombuffer(o, "<i4").astype(np.int64)).max()))
        rows.append((hashlib.sha256(o).hexdigest()[:16], now["n"], now["miss"], now["b2"]))
        assert s.disk_step() and (b % 4 or s.gui_frame()), s.b.crashes[-3:]
    print("SCENE " + json.dumps(dict(rows=rows, notes=notes, peak=peak, crashes=len(s.b.crashes))))


if sys.argv[1:2] == ["scene"]:
    scene(sys.argv[2] == "live")
    sys.exit(0)

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    fails += not ok


def tool(*a, cwd=None):
    return subprocess.run(a, capture_output=True, text=True, cwd=cwd)


if not os.path.exists("src/b2/b2place.list"):
    check("src/b2/b2place.list is there", False)
    sys.exit(1)
sys.path.insert(0, "src/b2")
sys.dont_write_bytecode = True
import b2place  # noqa: E402

BUILD = open("build.sh").read()
OUT = tool("sh", "-c", "\n".join(ln for ln in BUILD.splitlines() if ln.startswith(("BANK2_SRCS=", "BANK2_OBJS=", "B2_ID="))) + '\necho "$BANK2_SRCS"\necho "$B2_ID"')
SRCS, ID = OUT.stdout.splitlines()[0].split(), int(OUT.stdout.splitlines()[1], 16)
OBJS = [f"out/obj/{s}.o" for s in SRCS] + ["out/munchi_dsp.o"]
TABLE = b2place.entries()
PIECE = b2place.one_piece(TABLE)
found, lost = b2place.resolve(TABLE)
ITCM = [ln for ln in open("src/b2/itcm.list") if ln.strip() and not ln.startswith("#")]


# ---- 1: the list
check(f"1: the list's {len(TABLE)} lines: a bank-2 source each, a place 0..255, no function twice", len(TABLE) >= 20
      and all(o in SRCS and 0 <= n < 256 for o, _, n in TABLE) and len({t[:2] for t in TABLE}) == len(TABLE), TABLE)
check("1: every function it names is in this build", not lost and len(found) + (len(TABLE) - len(found) if ITCM else 0) == len(TABLE), lost)


# ---- 2: the link
def linked(d="out"):
    """[(address, size, object, section)] of bank 2, from the link's own map"""
    t = open(f"{d}/cave.map").read()
    return sorted((int(m[2], 16), int(m[3], 16), m[4], m[1]) for m in re.finditer(r"^ (\.\S+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S+\.o)$",
                                                                                 t[t.index("Linker script and memory map"):], re.M)
                  if B2 <= int(m[2], 16) < B2_END and int(m[3], 16))


def off_place(d="out", want=None):
    at = {(o, s): a for a, _, o, s in linked(d)}
    return [(o, s, hex(at.get((f"out/obj/{o}.o", s), 0)), n) for o, s, _, n in want or found if at.get((f"out/obj/{o}.o", s), 1) % 0x2000 != n]


L = linked()
nm = {p[2]: int(p[0], 16) for p in (ln.split() for ln in tool("arm-none-eabi-nm", "out/cave.elf").stdout.splitlines()) if len(p) == 3}
check(f"2: each of the {len(found)} is where the list wants it: its address modulo 8 KB is its place x 32", not off_place(), off_place())
sizes, bad_align = {}, []
where = {(o, s): a for a, _, o, s in L}
for o in OBJS:
    for m in re.finditer(r"^\s*\d+ (\.(?:text|rodata)\S*)\s+([0-9a-f]+) .* 2\*\*(\d+)", tool("arm-none-eabi-objdump", "-h", "-w", o).stdout, re.M):
        if int(m[2], 16):
            sizes[o, m[1]] = int(m[2], 16)
            if where.get((o, m[1]), 0) % (1 << int(m[3])):
                bad_align.append((o, m[1]))
code = [(a, n, o, s) for a, n, o, s in L if s != ".b2head"]
missing = [k for k, n in sizes.items() if [c[1] for c in code if c[2:] == k] != [n] and ".str1." not in k[1]     # (equal strings are linked once)
           and not (ITCM and k[1].startswith(".text"))]
over = [(hex(p[0]), hex(q[0])) for p, q in zip(L, L[1:]) if p[0] + p[1] > q[0]]
payload = open("out/bank2.bin", "rb").read()
LIMIT = int(re.search(r"#define B2_LIMIT\s+(0x[0-9a-fA-F]+)", open("src/b2/b2.h").read())[1], 16)
check(f"2: every code and constant section of the {len(OBJS)} objects ({len(sizes)}) is in the payload once and on its alignment, none over another, the "
      "header first", not missing and not bad_align and not over and L[0][0] == B2 and L[0][3] == ".b2head", (missing[:5], bad_align[:5], over[:5]))
check("2: no veneer", ITCM or not [n for n in nm if n.endswith("_veneer")], [n for n in nm if n.endswith("_veneer")])
end = max(a + n for a, n, _, _ in L)
free = sum(q[0] - p[0] - p[1] for p, q in zip(L, L[1:]))
check(f"2: the payload, {len(payload):,} B ({free:,} left unused between functions), ends in sectors 0-5 with {LIMIT - len(payload):,} B free (100 at least)",
      LIMIT == 0xC0000 and LIMIT - len(payload) >= 100 and end <= B2 + len(payload) <= B2_END and free < 0x18000, (len(payload), free))

# ---- 3: the pair
img = open("out/" + "+".join(SETS) + "/BLACKBOX.bin", "rb").read()
magic, pid, n, chk = struct.unpack_from("<4I", payload)
total = sum(struct.unpack(f"<{len(payload) // 4 - 4}I", payload[16:])) & 0xFFFFFFFF
want = struct.unpack_from("<I", img, nm["b2_expect_sum"] - 0x08040000)[0]
check(f"3: the payload's header (id {pid:#010x}, its length, its sum) is right, BBEXTRA.BIN is that payload, and bank 1 expects its sum",
      magic == 0x21324242 and pid == ID and n == len(payload) and chk == total == want and open("out/BBEXTRA.BIN", "rb").read() == payload,
      (hex(magic), hex(pid), hex(ID), n, len(payload), hex(chk), hex(total), hex(want)))

# ---- 4: the compiler
flags = [w.replace("$B2_ID", f"{ID:#010x}").replace("${B2LOAD_WRITE:-1}", "1") for w in re.search(r'^CFLAGS="([^"]*)"', BUILD, re.M)[1].split()]
own = {ln.split()[0]: ln.split()[1:] for ln in open("src/link/cflags.list") if ln.strip() and not ln.startswith("#")}
PLACED = sorted({o for o, _, _ in TABLE} - PIECE)


def assembly(o, *extra):
    t = tool("arm-none-eabi-gcc", *flags, *own.get(o, []), *extra, "-S", "-o", "-", paths.source(o + ".c"))
    return [ln for ln in t.stdout.splitlines() if not re.match(r"\s*\.(section\s+\.text|text\b|file\b|ident\b)", ln)] if not t.returncode else t.stderr


diff = [o for o in PLACED if (a := assembly(o)) != assembly(o, "-ffunction-sections") or len(a) < 100]
check(f"4: the {len(PLACED)} objects compiled with a section per function: the compiler's assembly is the same line for line", not diff, diff)

# ---- 5: later edits, in a copy
D = "out/b2place"
shutil.rmtree(D, ignore_errors=True)


def copy(kind, table):
    d = f"{D}/{kind}"
    os.makedirs(f"{d}/firmware")
    for sub in ("src", "patches"):
        shutil.copytree(sub, f"{d}/{sub}", ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("build.sh", "patch.py"):
        shutil.copy2(f, d)
    shutil.copy2("firmware/BLACKBOX-3.1.9.bin", f"{d}/firmware")
    open(f"{d}/src/b2/b2place.list", "w").write(table)
    return d


def build(d, *sed):
    if sed:
        t = open(f"{d}/build.sh").read()
        assert t.count(sed[0]) == 1, sed
        open(f"{d}/build.sh", "w").write(t.replace(*sed))
    return subprocess.run(["sh", "./build.sh"], cwd=d, capture_output=True, text=True, env={**os.environ, "BANK2_NEW": "1"})


LIST = open("src/b2/b2place.list").read()
edit = copy("edit", LIST + "gran_b2 no_such_function 7\n")
r = build(edit, "$OPT $SECT -c", '$OPT $SECT $(case $b in (gran_b2|smash) echo -O2;; esac) -c')
warn = [ln for ln in r.stderr.splitlines() if "WARNING" in ln]
now = tool(sys.executable, "-c", "import sys; sys.path.insert(0, 'src/b2'); import b2place, json; print(json.dumps(b2place.resolve(b2place.entries())))", cwd=edit)
got = json.loads(now.stdout) if not now.returncode else [[], [now.stderr]]
was = {(o, s): z for o, s, z, _ in found}
grew = [(o, s) for o, s, z, _ in got[0] if was.get((o, s), z) != z]
check(f"5: a name that is not there: the build says so, once, and goes on; {len(grew)} functions of other sizes: all {len(got[0])} are at their places",
      r.returncode == 0 and len(warn) == 1 and "gran_b2 no_such_function" in warn[0] and len(got[0]) == len(found) and len(grew) >= 2
      and not off_place(f"{edit}/out", [tuple(g) for g in got[0]]), (r.returncode, warn, grew, r.stderr[-300:]))
shutil.rmtree(edit)

# ---- 6: the sound, against the same sources with nothing placed
plain = copy("plain", "# nothing placed\n")
r = build(plain)
p = tool(sys.executable, "patch.py", *SETS, cwd=plain)
check("6: the same sources with an empty list build", r.returncode == 0 and p.returncode == 0, (r.stderr + p.stderr)[-300:])
jobs = {(t, m): subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), "scene", m], cwd=d, stdout=subprocess.PIPE, text=True)
        for t, d in (("plain", plain), ("placed", paths.ROOT)) for m in ("live", "off")}
res = {k: json.loads(o.split("SCENE ", 1)[1]) if "SCENE " in (o := j.communicate()[0]) else None for k, j in jobs.items()}
if all(res.values()):
    a, b = res["plain", "live"], res["placed", "live"]
    same = [k for k, (x, y) in enumerate(zip(a["rows"], b["rows"])) if x[:2] != y[:2]]
    check(f"6: {len(b['rows'])} blocks, {len(b['notes'])} notes: the same bytes, notes and instructions as unplaced, block by block",
          not same and a["notes"] == b["notes"] and len(b["notes"]) >= 16 and b["peak"] > 1 << 20 and len({r[0] for r in b["rows"]}) > 40
          and not a["crashes"] + b["crashes"], (same[:5], a["rows"][:2], b["rows"][:2], len(b["notes"]), b["peak"]))
    m = [sum(r[2] for r in q["rows"][8:]) / len(q["rows"][8:]) for q in (a, b)]
    check(f"6: instruction-cache misses a block: {m[1]:.0f}, unplaced {m[0]:.0f}: at least 8 % fewer", m[1] <= m[0] * 0.92, m)
    a, b = res["plain", "off"], res["placed", "off"]
    check("6: without BBEXTRA: the same bytes and instructions, none in bank 2", [r[:2] for r in a["rows"]] == [r[:2] for r in b["rows"]] and a["notes"] == b["notes"]
          and not any(r[3] for r in a["rows"] + b["rows"]) and b["peak"] > 1 << 20 and not a["crashes"] + b["crashes"], (a["peak"], b["peak"], b["crashes"]))
else:
    check("6: the scene runs on both images", False, [k for k, v in res.items() if not v])
shutil.rmtree(D, ignore_errors=True)
print(f"{fails} failed")
sys.exit(1 if fails else 0)
