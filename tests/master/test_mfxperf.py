"""2.5 master-bus speed-ups, same sound: the Clipper (clip.c) reads its history from registers, VHS (vhs.c) keeps its
state in true locals, Smash (smash.c) has its channel and band loops unrolled.
Each file is built alone with build.sh's flags and run under Unicorn on a fixed sequence (every type / knob swept over
its range, random settings, block sizes 1..256, restarts, a Clipper block without r). Every block's output AND the state
after it (Clipper: the whole struct, rings included; VHS: the state and the line; Smash: the whole struct) go into one
digest, pinned to the 2.4 files' (CYBER2.4 + peak fixes): bit for bit the same. The cost ceilings fail on the 2.4 files.
Smash at -O2 was measured slower (+0.2 % alone, unrolled -4.8 % vs -9.7 % at -Os), so it stays at -Os.
Prism's state in locals was identical but slower (+1.7 %), so Prism is unchanged.
The full image (the profile's mix, every Clipper / Smash / VHS setting in turn, every block's output): see FULL below."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib, os, random, struct, subprocess
import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_ARCH_ARM, UC_HOOK_BLOCK, UC_MODE_THUMB, Uc
from unicorn import arm_const as A
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


CF = ("-mcpu=cortex-m7 -mthumb -mfloat-abi=hard -mfpu=fpv5-d16 -Os -ffreestanding -nostdlib -fno-builtin -Wall -Wextra "
      "-Werror -Isrc -DB2_ID=0 -DB2LOAD_WRITE=1").split()
RAM, RET = 0x20000000, 0x080FFFF0


class Unit:
    def __init__(self, files):
        out = f"out/mfxperf/{'_'.join(files)}"
        os.makedirs(out, exist_ok=True)
        objs = []
        for f in files:
            subprocess.run(["arm-none-eabi-gcc", *CF, "-c", "-o", f"{out}/{f}.o", paths.source(f + ".c")], check=True)
            objs.append(f"{out}/{f}.o")
        open(f"{out}/l.ld", "w").write("SECTIONS { . = 0x08100000; .text : { *(.text .text.* .rodata .rodata.*) } "
                                       ".data : { *(.data .data.* .bss .bss.* COMMON) } }")
        subprocess.run(["arm-none-eabi-gcc", *CF[:4], "-nostdlib", "-T", f"{out}/l.ld", "-Wl,-e,0", "-o", f"{out}/x.elf",
                        *objs], check=True)
        subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", "-j", ".text", f"{out}/x.elf", f"{out}/x.bin"], check=True)
        self.sym = {p[2]: int(p[0], 16) for p in (l.split() for l in subprocess.run(
            ["arm-none-eabi-nm", f"{out}/x.elf"], capture_output=True, text=True).stdout.splitlines()) if len(p) == 3}
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.ctl_set_cpu_model(A.UC_CPU_ARM_MAX)
        uc.mem_map(0x08000000, 0x200000)
        uc.mem_write(0x08100000, open(f"{out}/x.bin", "rb").read())
        uc.mem_write(RET, b"\x00\xbf\x00\xbf")
        for a, n in ((RAM, 0x100000), (0x38800000, 0x1000), (0x58024000, 0x1000), (0xC0000000, 0x100000)):
            uc.mem_map(a, n)
        uc.reg_write(A.UC_ARM_REG_C1_C0_2, 0xF << 20)
        uc.reg_write(A.UC_ARM_REG_FPEXC, 0x40000000)
        md, cache = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}
        self.count = 0

        def blk(u, a, sz, _):
            k = cache.get((a, sz))
            if k is None:
                k = cache[(a, sz)] = len(list(md.disasm_lite(bytes(u.mem_read(a, sz)), a))) or 1
            self.count += k
        uc.hook_add(UC_HOOK_BLOCK, blk)

    def call(self, name, ints=(), floats=(), stack=()):
        uc, sp = self.uc, RAM + 0xF0000 - 4 * len(stack)
        uc.mem_write(sp, b"".join(struct.pack("<I", v) for v in stack))
        for k, v in enumerate(ints):
            uc.reg_write(getattr(A, f"UC_ARM_REG_R{k}"), v & 0xFFFFFFFF)
        for k, v in enumerate(floats):
            uc.reg_write(getattr(A, f"UC_ARM_REG_S{k}"), struct.unpack("<I", struct.pack("<f", v))[0])
        uc.reg_write(A.UC_ARM_REG_SP, sp)
        uc.reg_write(A.UC_ARM_REG_LR, RET | 1)
        uc.emu_start(self.sym[name] | 1, RET, count=50_000_000)

    def w(self, a, b):
        self.uc.mem_write(a, b)

    def r(self, a, n):
        return bytes(self.uc.mem_read(a, n))


S, L, R, P = 0x20010000, 0x20020000, 0x20030000, 0x20040000


def clip():
    m, rng, H, frames, ph = Unit(["clip"]), random.Random(7), hashlib.sha256(), 0, 0
    m.w(S, bytes(220))
    plan = [(t, a, sh, 128) for t in (1, 2) for a in range(0, 1001, 40) for sh in range(0, 1001, 40)]
    plan += [(rng.choice([0, 1, 2, 2, 1, 3, -1]) if rng.random() < 0.1 else rng.choice([1, 2]), rng.randint(-50, 1050),
              rng.randint(-50, 1050), rng.choice([1, 2, 3, 5, 7, 8, 13, 64, 127, 128, 129, 255, 256])) for _ in range(600)]

    def sig(n, kind, amp, ph):
        t = np.arange(n) + ph
        x = amp * np.sin(t * 0.03) if kind == 0 else amp * (np.array([rng.random() for _ in range(n)]) * 2 - 1) if kind == 1 \
            else amp * np.sign(np.sin(t * 0.11)) * (1 + 0.3 * np.sin(t * 0.007))
        return x.astype(np.float32)
    c0 = m.count
    for typ, a, sh, n in plan:
        kind, amp = rng.randrange(3), rng.choice([0.05, 0.4, 0.9, 1.0, 1.5, 3.0, 8.0])
        l, r = sig(n, kind, amp, ph), sig(n, (kind + 1) % 3, amp * 0.7, ph + 5)
        ph += n
        rz = rng.random() < 0.08                          # a block without r: its rings wait for the next one
        m.w(L, l.tobytes()), m.w(R, r.tobytes())
        m.call("clip_block", ints=(S, typ, L, 0 if rz else R), floats=(a * 0.001, sh * 0.001), stack=(n,))
        H.update(m.r(L, 4 * n) + m.r(R, 4 * n) + m.r(S, 220))
        frames += n if 1 <= typ <= 2 else 0
    return H.hexdigest()[:16], (m.count - c0) / frames


def vhs():
    m, rng, H, frames, ph = Unit(["vhs"]), random.Random(11), hashlib.sha256(), 0, 0
    plan = []
    for k in range(7):
        for v in list(range(0, 1001, 50)) + [1, 999]:
            kn = [rng.randint(0, 1000) for _ in range(7)]
            kn[k] = v
            plan.append((kn, 128))
    plan += [([rng.choice([0, 0, 1000, rng.randint(0, 1000)]) for _ in range(7)],
              rng.choice([1, 2, 3, 7, 64, 127, 128, 129, 256])) for _ in range(500)]
    c0 = m.count
    for kn, n in plan:
        if rng.random() < 0.03:
            m.w(0x38800f20, bytes(4))                     # master.c's restart
        t = np.arange(n) + ph
        ph += n
        amp = rng.choice([0.01, 0.3, 0.9, 1.5, 4.0])
        l = (amp * np.sin(t * 0.021) + amp * 0.3 * np.array([rng.random() - 0.5 for _ in range(n)])).astype(np.float32)
        r = (amp * np.sin(t * 0.017 + 1)).astype(np.float32)
        m.w(P, struct.pack("<7f", *[v * 0.001 for v in kn])), m.w(L, l.tobytes()), m.w(R, r.tobytes())
        m.call("vhs_block", ints=(P, L, R, n))
        H.update(m.r(L, 4 * n) + m.r(R, 4 * n) + m.r(0x38800b20, 0x448))
        frames += n
    return H.hexdigest()[:16], (m.count - c0) / frames


def smash():
    # 2.6: smash.c calls compm.c's comp_leave_smash / comp_leave_splice (the Limit -> Smash splice), linked as in bank 2.
    # RCC (0x58024000) reads 0, so fxedit_b2() gives 0: no switch pending, both return untouched; their instructions count
    m, rng, H, frames, ph = Unit(["smash", "compm"]), random.Random(5), hashlib.sha256(), 0, 0
    plan = [(d, t, 0.0, 128) for d in range(0, 1001, 50) for t in range(0, 1001, 100)]
    plan += [(rng.randint(-20, 1020), rng.randint(-20, 1020), rng.uniform(-24, 12),
              rng.choice([1, 2, 5, 64, 127, 128, 129, 256])) for _ in range(500)]
    m.call("smash_reset", ints=(S, 0x534d5331))
    c0 = m.count
    for d, t, off, n in plan:
        if rng.random() < 0.02:
            m.call("smash_reset", ints=(S, 0x534d5331))
        tt = np.arange(n) + ph
        ph += n
        amp = rng.choice([0.0, 1e-5, 0.003, 0.1, 0.5, 1.0, 3.0])
        l = (amp * (np.sin(tt * 0.004) + 0.5 * np.sin(tt * 0.3)) +
             amp * 0.2 * np.array([rng.random() - 0.5 for _ in range(n)])).astype(np.float32)
        r = (amp * np.sin(tt * 0.05 + 1)).astype(np.float32)
        m.w(L, l.tobytes()), m.w(R, r.tobytes())
        m.call("smash_block", ints=(S, L, R, n), floats=(d * 0.001, t * 0.001, float(np.float32(2.0 ** (-off * 0.16610)))))
        H.update(m.r(L, 4 * n) + m.r(R, 4 * n) + m.r(S, 176))
        frames += n
    return H.hexdigest()[:16], (m.count - c0) / frames


# digests of the 2.4 files (MFX_SRC=<a 2.4 tree's src> prints them), and per stereo frame: 2.4 -> 2.5 measured, ceiling
PIN = {"clip": ("872db8e69d1e5f0a", 215), "vhs": ("b46d010cc7dd1827", 215), "smash": ("46b174f9a9b34a49", 520)}   # 2.4: 250.6, 232.4, 546.6; 2.5: 189.8, 197.6, 493.3
for name, fn in (("clip", clip), ("vhs", vhs), ("smash", smash)):
    dg, per = fn()
    print(f"     {name}: digest {dg}, {per:.1f} instructions a stereo frame", flush=True)
    check(f"{name}: every block's output and state bit for bit the 2.4 file's", dg == PIN[name][0], f"{dg} vs {PIN[name][0]}")
    check(f"{name}: under {PIN[name][1]} instructions a stereo frame", per < PIN[name][1], f"{per:.1f}")
print(f"{fails} failure(s)")
sys.exit(1 if fails else 0)
