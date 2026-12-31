"""2.7 FAST CODE: hot bank-2 functions run from the core's ITCM (src/b2/itcm.c, src/b2/itcm.list, build.sh's .itcm).

 1. LINK: src/b2/itcm.list is not empty and every function it names is linked inside .itcm (0x00000400.. under 0x10000,
    16-aligned at both ends); bank 2 stores exactly that image right after its header (0x08100010), inside the summed
    payload. No long-branch veneer in the cave or in DEAD1 / DEAD2 (a cave byte would move; bank 1 never reaches ITCM).
    The five functions bank 1 calls by a BL whose bodies moved (smash_block, clip_block, motion_block, prism_block,
    wt_voice_read) stay in bank 2's flash as ONE b.w to a veneer whose target is their *_fast body in ITCM. Nothing
    in the patched image holds an ITCM function's address.
 2. PAIRING (disassembly): b2_paired calls itcm_load after the ECC scan and before it takes its B2_MARK down (a fault in
    the copy leaves the next boot unpaired); itcm_load calls nothing and pushes no more than b2_step, so b2_paired's
    deepest stack point is unchanged; no literal load. Nothing that runs before the pairing reaches ITCM: chop_rows_register
    (chopmode.c calls it at the app's build on b2_present alone), followed through every direct branch and veneer.
 3. COPY (module rig): b2_live's first call copies the image into ITCM byte for byte and leaves 0..0x3FF alone, in at most
    11 instructions per 8 bytes + 40; a word that does not read back (one bit flipped in ITCM after the stores, before the
    read-back) -> b2_live says 0: bank 2 not paired, effects bypassed.
 4. WHOLE FIRMWARE (fwrig, ITCM empty at power-on): with bank 2, the first instruction run in ITCM comes after b2chk says
    paired, with the image already in place, and ITCM code runs every block; WITHOUT BBEXTRA (bank 2 erased) ITCM stays
    empty and not one instruction runs there, the audio blocks run (stock's / 2.6's path), no crash.
 5. IDENTITY (module rig, FZ+DN as on the unit): 600 random blocks each of clip_block (Clean / Diode / Off), motion_block
    (Trem / Filter / Duck / Swell / Off) and smash_block, through bank 1's entry points (flash wrapper -> veneer -> ITCM),
    n of 0..256, edge amounts, tiny and huge inputs: every output and the whole state after each block hash to the digest
    the 2.6 base gave (pinned). Each call costs the base's instructions + 2 (the b.w and the veneer's ldr pc), no more.
 6. THE RIGS (emu.py): ITCM mapped for bank 2's code must not hide a null pointer: in a module rig a data read or write at
    0x0-0x3FF ends the run as an unmapped access; 0x400 (code, its literals) reads; a rig that fills 0x0-0xFFFF has RAM.
 7. SWITCHED OFF (2.7 as released: src/b2/itcm.list keeps every pair behind "#off"). While the list names
    nothing, the checks above that need code in ITCM give way to these: every pair is still there and still names a
    function of its source; .itcm is empty and the link made no veneer at all; bank 1's five BL targets branch to their
    *_fast body in bank 2; no code of the mod (cave, DEAD1 / DEAD2, bank 2) branches into 0x0-0xFFFF; nothing calls
    itcm_load; the pairing is mark up, scan, mark down, and leaves all of 0x0-0xFFFF alone; on a whole firmware, with and
    without BBEXTRA, ITCM stays empty and not one instruction runs there. One pair without its "#off" brings back all of
    1-4, the call in b2_paired included.
NOT run: cycles. The gain is measured with the cycle model (r27 H1 report): ITCM fetches are zero-wait and uncached.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import random
import struct
import subprocess

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_ERR_READ_UNMAPPED, UC_ERR_WRITE_UNMAPPED, UC_HOOK_BLOCK, UC_HOOK_CODE, UcError
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_R0, UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_S2, UC_ARM_REG_S3

os.environ.setdefault("BANK2_NEW", "1")
from emu import STACK, Emu  # noqa: E402

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
ELF = "out/cave.elf"
B2, CAVE_LO, CAVE_HI = 0x08100000, 0x080F1E78, 0x08100000
DEAD = ((0x08095328, 0x08095328 + 0x5E8), (0x08096754, 0x08096754 + 0x380))
TRAMP = ("smash_block", "clip_block", "motion_block", "prism_block", "wt_voice_read")
BCC = ("eq", "ne", "hs", "lo", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le")
B2CHK = 0x2405FFF3                                         # cpu.c's M->b2chk (B2_PAIR = bits 0-1, 1 = paired)
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


listed = [ln.split() for ln in open("src/b2/itcm.list") if ln.strip() and not ln.startswith("#")]
off = [ln.split()[1:] for ln in open("src/b2/itcm.list") if ln.startswith("#off ")]
ON = bool(listed)


def fast(label, cond, detail=""):
    """a check of code in ITCM: asked while itcm.list names functions (section 7 asks its own while it does not)"""
    if ON:
        check(label, cond, detail)


nm = subprocess.run(["arm-none-eabi-nm", "-S", ELF], capture_output=True, text=True, check=True).stdout.splitlines()
sym, size, names = {}, {}, {}
for line in nm:
    p = line.split()
    if len(p) >= 3:
        sym[p[-1]] = int(p[0], 16)
        if len(p) == 4:
            size[p[-1]] = int(p[1], 16)
        if p[-2] in "Tt":
            names.setdefault(int(p[0], 16) & ~1, p[-1])
IV, IE, IL = sym.get("__itcm_vma", 0), sym.get("__itcm_end", 0), sym.get("__itcm_lma", 0)
payload = open("out/bank2.bin", "rb").read()
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)

ONLY = os.environ.get("ONLY", "")                      # ONLY=identity: section 5 alone
e = Emu(IMG, ELF)
for base, n in ((0x38800000, 0x1000), (0x58024000, 0x1000)):
    e.uc.mem_map(base, n)
counted = [0]
nins = {}


def _blk(u, a, sz, _):
    n = nins.get((a, sz))
    if n is None:
        n = nins[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
    counted[0] += n


# ------------------------------------------------- 5. identity (run first; ONLY=identity runs it alone: how its pins were taken)
# taken on the 2.6 base (HEAD 1a1c9c7) with ONLY=identity: digests, and each function's worst call in instructions
PIN = {"clip_block": "86664633ccf74063", "motion_block": "c55b4d90a3fcc101", "smash_block": "ab630bcc554b4511"}
BASE_COST = {"clip_block": 64161, "motion_block": 9183, "smash_block": 138544}
# the flash entry's b.w and the veneer's ldr pc; smash also reaches comp_leave_splice (bank 2) through a veneer
EXTRA = {"clip_block": 2, "motion_block": 2, "smash_block": 3}
ST, L, R = 0x24070000, 0x24074000, 0x24075000
FZDN = e.uc.reg_read(UC_ARM_REG_FPSCR) | 0x03000000
h_all = e.uc.hook_add(UC_HOOK_BLOCK, _blk)              # every instruction counted, for this section


def run(fn, seed):
    rng = random.Random(seed)
    dig = hashlib.sha256()
    e.uc.mem_write(ST, bytes(0x400))
    if fn == "smash_block":
        e.call("smash_reset", ST, 0x534D5331)
    worst = 0
    for k in range(600):
        n = rng.choice((0, 1, 7, 33, 64, 128, 128, 128, 256))
        amp = rng.choice((1e-30, 1e-6, 0.1, 0.9, 1.0, 4.0, 1e6))
        buf = [rng.uniform(-amp, amp) if rng.random() > 0.05 else rng.choice((0.0, -0.0, 1e-40)) for _ in range(2 * n)]
        e.uc.mem_write(L, struct.pack(f"<{n}f", *buf[:n]))
        e.uc.mem_write(R, struct.pack(f"<{n}f", *buf[n:]))
        e.uc.reg_write(UC_ARM_REG_FPSCR, FZDN)
        p = [rng.choice((-0.1, 0.0, 0.25, 0.5, 1.0, 1.2, rng.random())) for _ in range(4)]
        for reg, v in zip((UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_S2, UC_ARM_REG_S3), p):
            e.uc.reg_write(reg, struct.unpack("<I", struct.pack("<f", v))[0])
        counted[0] = 0
        if fn == "smash_block":                           # (s, depth, time, push, l, r, n): s r0, l r1, r r2, n r3
            e.call(fn, ST, L, R, n)
        else:                                             # (s, type, floats.., l, r, n): n on the stack
            e.w32(STACK, n)
            e.call(fn, ST, rng.choice((0, 1, 2, 2, 1, 3) if fn == "clip_block" else (0, 1, 2, 3, 4, 5)), L, R)
        worst = max(worst, counted[0])
        dig.update(bytes(e.uc.mem_read(L, 4 * n)) + bytes(e.uc.mem_read(R, 4 * n)) + bytes(e.uc.mem_read(ST, 0x400)))
    return dig.hexdigest()[:16], worst


for fn, seed in (("clip_block", 27), ("motion_block", 28), ("smash_block", 29)):
    d, worst = run(fn, seed)
    print(f"     {fn}: digest {d}, worst call {worst:,} instructions")
    check(f"{fn}: 600 random blocks through bank 1's entry give the 2.6 base's outputs and state (digest {d})",
          d == PIN[fn], (d, PIN[fn]))
    if fn in BASE_COST:
        check(f"...the worst call costs the base's + {EXTRA[fn]} at most ({worst:,} against {BASE_COST[fn]:,})",
              worst <= BASE_COST[fn] + EXTRA[fn], (worst, BASE_COST[fn]))

e.uc.hook_del(h_all)
if ONLY == "identity":
    print(f"\n{fails} failure(s)")
    sys.exit(1 if fails else 0)

# ------------------------------------------------------------------------------------------------------- 1. link
fast(f"src/b2/itcm.list names {len(listed)} functions, each an 'object function' pair", len(listed) >= 20
      and all(len(x) == 2 and paths.is_source(x[0] + ".c") for x in listed), listed[:3])
fast(f".itcm is linked for ITCM {IV:#x}..{IE:#x} ({IE - IV:,} B: under 0x10000, the first KB left alone, 16-aligned both "
      f"ends) and stored at {IL:#x}, right after bank 2's header", IV == 0x400 and IV < IE <= 0x10000 and IV % 16 == 0
      and IE % 16 == 0 and IL == B2 + 16, (hex(IV), hex(IE), hex(IL)))
image = b""
if IE > IV:
    subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", "-j", ".itcm", ELF, "out/itcm_check.bin"], check=True)
    image = open("out/itcm_check.bin", "rb").read()
    os.remove("out/itcm_check.bin")
hlen = struct.unpack_from("<I", payload, 8)[0]
check("bank 2 stores exactly that image at that place, inside the payload the header's length and sum cover",
      len(image) == IE - IV and payload[16:16 + len(image)] == image and 16 + len(image) <= hlen == len(payload),
      (len(image), hlen, len(payload)))
missing = [f for _, f in listed if not IV <= sym.get(f, 0) < IE]
fast("every function src/b2/itcm.list names is linked in ITCM", listed and not missing, missing)
veneers = {n: a for n, a in sym.items() if n.endswith("_veneer")}
wrong = {n: hex(a) for n, a in veneers.items() if CAVE_LO <= a < CAVE_HI or any(lo <= a < hi for lo, hi in DEAD)}
fast(f"no long-branch veneer in the cave or in DEAD1 / DEAD2 ({len(veneers)} veneers: "
      f"{sum(IV <= a < IE for a in veneers.values())} in ITCM, {sum(B2 <= a < B2 + len(payload) for a in veneers.values())} "
      "in bank 2)", veneers and not wrong, wrong)
bad = {}
for f in TRAMP:
    a = sym.get(f, 1) & ~1
    ins = list(md.disasm(bytes(e.uc.mem_read(a, 4)), a, 1))
    ven = sym.get(f"__{f}_fast_veneer", 0)
    word = struct.unpack("<HHI", bytes(e.uc.mem_read(ven, 8))) if ven else None
    ok = (B2 <= a < B2 + len(payload) and ins and ins[0].mnemonic == "b.w" and int(ins[0].op_str[1:], 16) == ven
          and word == (0xF85F, 0xF000, sym.get(f"{f}_fast", 0) | 1) and IV <= sym.get(f"{f}_fast", 0) < IE)
    if not ok:
        bad[f] = (hex(a), ins and (ins[0].mnemonic, ins[0].op_str), hex(ven), word)
fast(f"bank 1's {len(TRAMP)} BL targets stay in bank 2's flash as one b.w each to a veneer into their *_fast body in ITCM",
      not bad, bad)
img = open(IMG, "rb").read()
starts = {a for a, nme in names.items() if IV <= a < IE}
held = [hex(a) for lo, hi in ((CAVE_LO, 0x08040000 + len(img)),) + DEAD for a in range(lo, hi - 3, 2)
        if (struct.unpack_from("<I", img, a - 0x08040000)[0] & ~1) in starts and struct.unpack_from("<I", img, a - 0x08040000)[0] & 1]
fast("no word of the mod's bank-1 code (cave, DEAD1 / DEAD2: hook pairs, tables, pools) is an ITCM function's address",
      starts and not held, held[:4])

# ---------------------------------------------------------------------------------------------------- 2. pairing


def dis(name):
    a = sym[name] & ~1
    return list(md.disasm(bytes(e.uc.mem_read(a, size[name])), a))


bls = [(i.address, int(i.op_str[1:], 16) & ~1) for i in dis("b2_paired") if i.mnemonic == "bl"]
at_load = [a for a, t in bls if t == sym.get("itcm_load", 1) & ~1]
fast("b2_paired has one call of itcm_load (its order against the scan and the mark: section 3, as run)", len(at_load) == 1,
      at_load)


def frame(name):
    ins = dis(name)
    regs = ins[0].op_str.strip("{}").split(", ") if ins[0].mnemonic in ("push", "push.w") else []
    calls = [i for i in ins if i.mnemonic in ("bl", "blx") or (i.mnemonic.startswith("sub") and i.op_str.startswith("sp"))
             or (i.mnemonic.startswith("push") and i is not ins[0])]
    lits = [i for i in ins if "[pc" in i.op_str]
    return 4 * len(regs), calls, lits


f_load, f_step = frame("itcm_load"), frame("b2_step")
check(f"itcm_load calls nothing, loads no literal and pushes no more than b2_step ({f_load[0]} B against {f_step[0]} B): "
      "b2_paired's deepest stack point is where it was", not f_load[1] and not f_load[2] and f_load[0] <= f_step[0],
      (f_load, f_step[0]))


def reach(roots):
    """every address reached from roots through direct branches, veneers followed (bank 2 + ITCM)"""
    seen, todo, hit = set(), [sym[r] & ~1 for r in roots], []
    fstarts = sorted(names)
    while todo:
        a = todo.pop()
        if a in seen:
            continue
        seen.add(a)
        if IV <= a < IE:
            hit.append(names.get(a, hex(a)))
            continue
        nme = names.get(a)
        if not nme or nme not in size or not B2 <= a < B2 + len(payload):
            continue
        if nme.endswith("_veneer"):
            todo.append(struct.unpack("<I", bytes(e.uc.mem_read(a + 4, 4)))[0] & ~1)
            continue
        for i in md.disasm(bytes(e.uc.mem_read(a, size[nme])), a):
            if i.mnemonic in ("bl", "b.w", "b") and i.op_str.startswith("#"):
                t = int(i.op_str[1:], 16)
                if not a <= t < a + size[nme]:
                    todo.append(t)
    return seen, hit


seen, hit = reach(["chop_rows_register"])
check(f"what runs before the pairing (chop_rows_register at the app's build, {len(seen)} entries followed) never "
      "reaches ITCM", len(seen) > 1 and not hit, hit)

# ------------------------------------------------------------------------------------------------------- 3. copy
load_lo, load_hi = sym.get("itcm_load", 1) & ~1, (sym.get("itcm_load", 1) & ~1) + size.get("itcm_load", 0)
dcimvac_at = next(i.address for i in dis("b2_paired") if i.mnemonic == "str" and "#" not in i.op_str
                  and i.op_str.endswith("]"))           # the scan's first `str a, [DCIMVAC]` (register only)
e.uc.hook_add(UC_HOOK_BLOCK, _blk, begin=load_lo, end=max(load_lo, load_hi - 1))


order = []
e.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: order.append(("mark", e.arg(0), e.arg(1))),
              begin=sym["bkp_put"] & ~1, end=sym["bkp_put"] & ~1)
e.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: order.append(("load", bytes(u.mem_read(0x52002110, 4)))),
              begin=load_lo, end=load_lo)
e.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: order.append(("scan", 0)), begin=dcimvac_at, end=dcimvac_at)


def first_live(flip=None):
    e.uc.mem_write(0, bytes(0x10000))                     # ITCM as at power-on
    e.meter_up()
    e.w32(0x388003C8, 0)                                  # no scan mark left by an earlier boot
    counted[0] = 0
    order.clear()
    h = None
    if flip is not None:
        dsb = next(i.address for i in dis("itcm_load") if i.mnemonic == "dsb")

        def corrupt(u, a, sz, _):
            u.mem_write(flip, bytes([u.mem_read(flip, 1)[0] ^ 0x10]))
        h = e.uc.hook_add(UC_HOOK_CODE, corrupt, begin=dsb, end=dsb)
    e.call("b2_live", count=12_000_000)
    if h is not None:
        e.uc.hook_del(h)
    return e.uc.reg_read(UC_ARM_REG_R0), bytes(e.uc.mem_read(0, 0x10000)), counted[0]


r, itcm, cost = first_live()
fast(f"b2_live's first call: paired, ITCM[{IV:#x}..{IE:#x}] is the image byte for byte, 0..0x3FF and the rest untouched",
      r == 1 and image and itcm[IV:IE] == image and itcm[:IV] == bytes(IV) and itcm[IE:] == bytes(0x10000 - IE), r)
seq = [x[0] if x[0] != "mark" else ("mark", x[2]) for x in order]
seq = [x for k, x in enumerate(seq) if not k or x != seq[k - 1]]
fast(f"...in this order: the mark up (B2_MARK_SCANNING), the ECC scan, the copy with the flash's ECC flags clear, the mark "
      f"down (0): a fault in the copy leaves the mark up for the next boot ({seq})",
      len(seq) == 4 and seq[0][0] == "mark" and seq[0][1] != 0 and seq[1] == "scan" and seq[2] == "load"
      and seq[3] == ("mark", 0) and all(x[1] == bytes(4) for x in order if x[0] == "load"), (seq, order[-3:]))
fast(f"...the copy and its read-back cost {cost:,} instructions: at most 11 per 8 bytes + 40 ({11 * len(image) // 8 + 40:,})",
      0 < cost <= 11 * len(image) // 8 + 40, cost)
for where in (IV, IV + len(image) // 2 + 4, IE - 1):
    r, _, _ = first_live(flip=where)
    fast(f"one bit flipped in ITCM at {where:#x} after the stores -> b2_live says 0 (bank 2 not paired, effects bypassed)",
          r == 0, r)
r, itcm, _ = first_live()
if not ON:                                                  # ------------------------------------- 7. switched off (module part)
    lost = [x for x in off if len(x) != 2 or not paths.is_source(x[0] + ".c") or not B2 <= sym.get(x[1], 0) < B2 + len(payload)]
    check(f"OFF: itcm.list still holds its {len(off)} pairs behind '#off', each naming a source and a function linked in "
          "bank 2's flash", len(off) >= 32 and not lost, lost[:3])
    check(f"OFF: .itcm is empty ({IE - IV} B) and the link made no veneer", IV == IE and not veneers, (hex(IV), hex(IE), veneers))
    astray = {}
    for f in TRAMP:
        a, ins = sym.get(f, 1) & ~1, None
        ins = next(md.disasm(bytes(e.uc.mem_read(a, 4)), a, 1), None)
        body = sym.get(f"{f}_fast", 0) & ~1
        if not (B2 <= a < B2 + len(payload) and B2 <= body < B2 + len(payload) and ins and ins.mnemonic in ("b", "b.w")
                and int(ins.op_str[1:], 16) == body):
            astray[f] = (hex(a), hex(body), ins and (ins.mnemonic, ins.op_str))
    check(f"OFF: bank 1's {len(TRAMP)} BL targets each branch straight to their *_fast body, in bank 2's flash", not astray, astray)
    into, callers, code = [], [], 0
    for f, a in sym.items():
        a &= ~1
        if f not in size or not (CAVE_LO <= a < B2 + len(payload) or any(lo <= a < hi for lo, hi in DEAD)):
            continue
        for i in md.disasm(bytes(e.uc.mem_read(a, size[f])), a):
            code += 1
            if i.mnemonic.split(".")[0] in ("b", "bl", "blx") + tuple("b" + c for c in BCC) and i.op_str.startswith("#"):
                t = int(i.op_str[1:], 16)
                if t < 0x10000:
                    into.append((f, hex(i.address), hex(t)))
                if t & ~1 == sym["itcm_load"] & ~1:
                    callers.append(f)
    check(f"OFF: no branch of the mod's code ({code:,} instructions of the cave, DEAD1 / DEAD2 and bank 2) goes to 0x0-0xFFFF, "
          "and nothing calls itcm_load", code > 50_000 and not into and not callers, (code, into[:3], callers[:3]))
    check("OFF: b2_live's first call pairs and leaves all of ITCM (0x0-0xFFFF) as at power-on", r == 1 and itcm == bytes(0x10000), r)
    check(f"OFF: ...in this order: the mark up, the ECC scan, the mark down ({seq})", len(seq) == 3 and seq[0][0] == "mark"
          and seq[0][1] != 0 and seq[1] == "scan" and seq[2] == ("mark", 0), seq)

# ---------------------------------------------------------------------------------------------- 4. whole firmware
import fwrig  # noqa: E402

state = {}


class Watched(fwrig.Boot):
    """fwrig's boot, ITCM watched from reset: the first instruction run there and what b2chk said at that moment"""

    def __init__(self, firmware, b2live=True):
        super().__init__(firmware, b2live)
        st = state[b2live] = dict(first=None, blocks=0, image_then=None)

        def on_itcm(u, a, sz, _):
            if st["first"] is None:
                st["first"] = (a, bytes(u.mem_read(B2CHK, 1))[0] & 3, self.stage)
                st["image_then"] = bytes(u.mem_read(IV, len(image))) == image
            st["blocks"] += 1
        self.uc.hook_add(UC_HOOK_BLOCK, on_itcm, begin=IV if ON else 0, end=IE - 1 if ON else 0xFFFF)


fwrig.Boot = Watched
for live in (True, False):
    sim = fwrig.Sim(IMG, b2live=live)
    ok = sim.ok
    for _ in range(24):
        ok = ok and sim.step()
    st = state[live]
    paired = sim.call(sim.e.sym["b2_state"], on="audio")[1] & 3
    rest = bytes(sim.uc.mem_read(0, 0x10000))
    if live:
        check(f"with bank 2: a real boot and 24 steps run, bank 2 paired ({paired}), ITCM holds the image and nothing else",
              ok and paired == 1 and rest[IV:IE] == image and rest[:IV] == bytes(IV) and rest[IE:] == bytes(0x10000 - IE),
              (ok, paired, sim.b.crashes[:2]))
        fast(f"...the first instruction run in ITCM ({st['first'] and hex(st['first'][0])}, {st['first'] and st['first'][2]}) "
              f"came after b2chk said paired, the image already in place; ITCM code ran {st['blocks']:,} blocks",
              st["first"] and st["first"][1] == 1 and st["image_then"] and st["blocks"] > 24, st)
        if not ON:
            check("OFF: ...ITCM is still empty after it, and not one instruction ran there", rest == bytes(0x10000)
                  and st["first"] is None and st["blocks"] == 0, st)
    else:
        check("WITHOUT BBEXTRA (bank 2 erased): a real boot and 24 steps run, not paired, ITCM empty, not one instruction "
              "run there", ok and paired != 1 and rest == bytes(0x10000) and st["first"] is None,
              (ok, paired, st, sim.b.crashes[:2]))
fwrig.Boot = Watched.__bases__[0]

# ------------------------------------------------------------------------------------------------ 6. the rigs' null trap
RD, WR, AT = bytes.fromhex("00687047"), bytes.fromhex("41607047"), [0x24001000]    # ldr r0,[r0] / str r1,[r0,#4]; bx lr
t = Emu(IMG, ELF)


def touch(code, r0):
    """the two instructions on a pointer r0 in a module rig -> the error that ended the run (Unicorn's number), None"""
    AT[0] += 0x10
    t.uc.mem_write(AT[0], code)
    try:
        t.call(AT[0], r0)
    except UcError as ex:
        return ex.errno
    return None


got = [touch(RD, 0), touch(WR, 0), touch(RD, 0x3FC), touch(WR, 0x3F8), touch(RD, 0x400)]
t.uc.mem_write(0, bytes(0x10000))
got += [touch(RD, 0), touch(WR, 0)]
check("a null pointer in a module rig: a read at 0 and 0x3fc, a write at 4 and 0x3fc end the run (UC_ERR_READ_UNMAPPED / "
      "WRITE_UNMAPPED); 0x400 reads; none once the rig itself filled 0x0-0xffff (as a boot rig's power-on)",
      got == [UC_ERR_READ_UNMAPPED, UC_ERR_WRITE_UNMAPPED] * 2 + [None] * 3, got)

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
