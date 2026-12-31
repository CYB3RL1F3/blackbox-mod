"""2.7: the reverb's plate lines in fast RAM (fx2_room.c rvf_boot / rvf_move / rv_core_b2), patched image under Unicorn,
FZ + DN set as on the unit (stock's reset @0x080403e4).

Stock's constructor FUN_08074d1c takes the plate's six 32 KB lines from its DTCM pool, which sends anything over
0x42cc B to SDRAM. With bank 2 live, five of them move at the first core call of the boot: buffer 6 to DTCM
0x20014800..0x2001c7ff, buffers 7-10 to SRAM1-3 0x30027c00..0x30047bff; the boot (the app built in main, before the
scheduler) zeroes and checks the targets first. Checked:
 M module rig (the plate built by stock's constructor, fx2_core_thunk called as the reverb's process method does):
   1 the boot step: a word every 256 B written with its address and read back, then every word written with zeros
     and read back; zero after it, RVF_READY; once a boot (a second call writes nothing); its cost once a boot.
   2 the move: the five state words point at the targets after the first core call, buffer 11 stays; Plate, a Type
     switch to Room and back (the clears of 2.6), Room's tail: L and R bit for bit the run with nothing moved and the
     base tree's pinned digest; after the move no read or write of the old SDRAM lines.
   3 nothing moves when the lines may not hold the constructor's zeros or the targets are not proved: no boot step,
     the stock plate core run first (b2_live() with no verdict yet: word 0x17 moved), a core call already seen this
     boot, a read-back that differs in either pass (RVF_BAD), the SRAMs' clocks not on, no J3 block (then the boot
     step writes no target either). Each: output bit for bit the base's.
   4 cost: instructions a block, Plate and Room, moved and not moved, against the base tree's pinned costs.
 F whole firmware (fwrig: boot, the three tasks; the reverb kept running with the same noise each run, as
   test_fxdr.py): bank 2 live: READY after boot, targets zero; no write to them between the boot step and the first core
   call; the lines move then; Plate -> Room -> Plate; audio out bit for bit the same image with the move disabled and
   the base tree's pinned digest; no access to the old SDRAM lines after the move; stock's DTCM pool still 0xea30 at
   the end (it never reaches the lines). Without bank 2 (BBEXTRA.BIN never written): no target written from reset on,
   the lines stay in SDRAM, audio bit for bit the base's without bank 2.
NOT run: cycles, caches, SDRAM / SRAM latency (the emulator counts instructions); the gain is in cycles (fewer SDRAM
fills) and was measured on the cycle model (research r27/ram: owner -0.58 / live -0.92 points of a block, priors).
RVFAST_PIN=1 prints the scenario digests and costs (run on the base tree to pin them)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import math
import os
import struct

os.environ.setdefault("BANK2_NEW", "1")
import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R4

from emu import STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
PIN = os.environ.get("RVFAST_PIN") == "1"
FAILS = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    if not cond:
        FAILS.append(label)


# the base tree's (2.6, HEAD 1a1c9c7, dev build) values for this file's scenarios (RVFAST_PIN=1 there)
BASE = {
    "m_digest": "b08d13c7bb1ac535", "m_plate_cost": 47175, "m_room_cost": 91509,
    "f_digest": "1aa173799c296d42", "f_nob2_digest": "45cbdbfd505721ca",
}


def pinned(name, got):
    if PIN:
        print(f"PIN {name} {got!r}", flush=True)
    return BASE.get(name)


DTCM_T, D2_T, LINE = 0x20014800, 0x30027C00, 0x8000
TARGETS = ((DTCM_T, LINE), (D2_T, 4 * LINE))
WORDS = (0x08, 0x0B, 0x0E, 0x11, 0x14, 0x19, 0x1E, 0x21, 0x25, 0x27, 0x29, 0x2B)   # fx2.h bufs[]: state word a buffer
MOVED = {0x1E: DTCM_T, 0x21: D2_T, 0x25: D2_T + LINE, 0x27: D2_T + 2 * LINE, 0x29: D2_T + 3 * LINE}
J3_FXEDIT, RVF_BOOT, RVF_CORE = 0x3290, 0x24, 0x25          # j3.h, fxedit.h: struct fxedit's rvf_boot / rvf_core
SDRAM_BUFS = (0x1E, 0x21, 0x25, 0x27, 0x29, 0x2B)            # buffers 6-11: the pool hands them to SDRAM
BOOT_WRITES = 5 * LINE // 4 + 2 * (5 * LINE // 256)          # 32-bit writes the emulator sees: zeros + the probes


def zero(uc, a, n):
    return not any(bytes(uc.mem_read(a, n)))


# ===================================================================================================== M: module rig
class Rig:
    """an Emu with FZ + DN, an instruction counter, master.c's block with the J3 block in it, DTCM and SRAM1-3"""
    def __init__(self):
        e = self.e = Emu(IMG, "out/cave.elf")
        uc = self.uc = e.uc
        uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
        for a, n in ((0x38800000, 0x1000), (0x58024000, 0x1000), (0xC0000000, 0x800000), (0x20000000, 0x20000),
                     (0x30000000, 0x48000)):
            uc.mem_map(a, n)
        self.MB, self.J3 = 0xC0600000, 0xC0700000
        self.n, self.on, self.cache, self.md = 0, False, {}, Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        uc.hook_add(UC_HOOK_BLOCK, self._blk)

    def _blk(self, uc, addr, size, _):
        if self.on:
            c = self.cache.get((addr, size))
            if c is None:
                c = self.cache[(addr, size)] = sum(1 for _ in self.md.disasm(bytes(uc.mem_read(addr, size)), addr))
            self.n += c

    def call(self, *a, **kw):
        self.n, self.on = 0, True
        try:
            self.e.call(*a, **kw)
        finally:
            self.on = False
        return self.n


r = Rig()
e, uc = r.e, r.uc
STATE, POOL, OBJ, APPFX, RARR = 0x24040000, 0xC0000000, 0x24041000, 0x24020088 + 0x2FC0, 0x24042000
IN, OL, OR_ = 0x24043000, 0x24044000, 0x24045000
NR = 160
ALLOC = [POOL]
HAS_BOOT = "rvf_boot" in e.sym


def alloc():
    n = e.arg(0)
    a = ALLOC[0]
    ALLOC[0] += (n + 15) & ~15
    e.ret(a)


e.stubs[0x080443A8] = alloc                                # stock's DTCM pool: everything from SDRAM here


def w(a):
    return e.r32(a) & 0xFFFFFFFF


def words():
    return {k: w(STATE + 4 * k) for k in WORDS}


def reset(j3=True):
    """a boot: backup SRAM and the J3 block cleared, master.c's block found, the plate built by stock's constructor"""
    uc.mem_write(0x38800000, b"\0" * 0x1000)
    uc.mem_write(r.J3, b"\0" * 0x8000)
    e.w32(0x580244E0, (1 << 28) if j3 else 0)                # backup SRAM's clock (master_block_b2 / fxedit_b2 ask)
    e.w32(0x580244DC, 0)                                     # RCC_AHB2ENR: the boot step sets SRAM1-3's clocks
    if j3:
        e.w32(0x38800F70, r.MB)
        e.w32(0x38800F74, r.MB ^ 0x5052534D)
        e.w32(r.MB + 0x56800 + 0x3E104, r.J3)
    for a, n in TARGETS:                                     # stale contents (a warm reset): not zero
        uc.mem_write(a, bytes([0x5A]) * n)
    uc.mem_write(STATE, b"\0" * 0x200)
    ALLOC[0] = POOL
    uc.mem_write(POOL, b"\0" * 0x40000)
    e.call(0x08074D1C, STATE)
    uc.mem_write(STATE, struct.pack("<ff", 0.6 * 0.93, 0.3))


def rv_select(t):
    rs = {0x1D7: 500, 0x1D8: 300, 0x1D9: 500, 0x1DA: 1000}
    data = struct.pack("<HHI", 0x37, 0, 600) + struct.pack("<HHI", 0x198, 0, t) + b"".join(struct.pack("<HHI", k, 0, x) for k, x in rs.items())
    uc.mem_write(RARR, data)
    e.w32(APPFX + 0x18 + 4, RARR)
    uc.mem_write(APPFX + 0x18 + 10, struct.pack("<H", 2 + len(rs)))
    e.w32(OBJ + 0x18, 3 << 16 | 1 << 8)


def tone(b, on=True):
    return [(0.3 * math.sin(2 * math.pi * 300 * (b * NR + i) / 29800) + 0.3 * math.sin(2 * math.pi * 470 * (b * NR + i) / 29800))
            if on else 0.0 for i in range(NR)]


def block(x):
    uc.mem_write(IN, struct.pack(f"<{NR}f", *x))
    uc.reg_write(UC_ARM_REG_R4, OBJ)
    e.w32(STACK, NR)
    c = r.call("fx2_core_thunk", STATE, IN, OL, OR_, count=20_000_000)
    return bytes(uc.mem_read(OL, 4 * NR)) + bytes(uc.mem_read(OR_, 4 * NR)), c


# Plate (tail sounding) -> Room (blocks 50..: fade, two clears, Room) -> Plate (80..), the tone on in 0..39 and 55..69
TYPES = [0] * 50 + [1] * 30 + [0] * 30
TONE = [b < 40 or 55 <= b < 70 for b in range(len(TYPES))]


def scenario(boot=False, before=None, after_first=None, watch_old=False):
    """-> digest of L and R over the run, mean instructions a block (Plate 10..39, Room 60..69), the state's words after
    the first block, old-line accesses after the move, the boot step's instructions"""
    reset()
    bootc = r.call("rvf_boot", count=40_000_000) if boot else 0
    if before:
        before()
    old = [(w(STATE + 4 * k), LINE) for k in MOVED]
    hits, hooks = [], []
    out, cs, first = hashlib.sha256(), [], None
    for b, t in enumerate(TYPES):
        rv_select(t)
        o, c = block(tone(b, TONE[b]))
        out.update(o)
        cs.append(c)
        if b == 0:
            first = words()
            if after_first:
                after_first()
            if watch_old:
                for a, n in old:
                    hooks.append(uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE,
                                             lambda u, acc, ad, sz, v, _: hits.append((ad, u.reg_read(UC_ARM_REG_PC))),
                                             begin=a, end=a + n - 1))
    for h in hooks:
        uc.hook_del(h)
    return dict(digest=out.hexdigest()[:16], plate=sum(cs[10:40]) // 30, room=sum(cs[60:70]) // 10, first=first,
                hits=hits, bootc=bootc, old=old)


def fx():
    return r.J3 + J3_FXEDIT


def watch_targets():
    got = []
    hs = [uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, acc, ad, sz, v, _: got.append(ad), begin=a, end=a + n - 1)
          for a, n in TARGETS]
    return got, hs


# ---- the base tree's run (no boot step: nothing moves there either) and its pins
plain = scenario()
pinned("m_digest", plain["digest"])
pinned("m_plate_cost", plain["plate"])
pinned("m_room_cost", plain["room"])
check(f"M nothing moves without the boot step (the state's buffer words as the constructor left them)",
      all(plain["first"][k] >= 0xC0000000 for k in SDRAM_BUFS), {hex(k): hex(v) for k, v in plain["first"].items()})
if BASE["m_digest"]:
    check(f"M the run with nothing moved: L and R bit for bit the base tree's ({plain['digest']})",
          plain["digest"] == BASE["m_digest"], (plain["digest"], BASE["m_digest"]))

# ---- 1 the boot step
check("M the boot step exists (fx2_room.c rvf_boot)", HAS_BOOT)
if HAS_BOOT:
    reset()
    got, hs = watch_targets()
    bootc = r.call("rvf_boot", count=40_000_000)
    for h in hs:
        uc.hook_del(h)
    nw = len(got)
    check(f"M 1 the boot step: every target word written with zeros, one in 32 with its address first ({nw:,} 32-bit "
          f"writes), all zero after it, SRAM1-3's clocks on, RVF_READY",
          nw == BOOT_WRITES and all(zero(uc, a, n) for a, n in TARGETS) and e.r8(fx() + RVF_BOOT) == 1
          and w(0x580244DC) & 0xE0000000 == 0xE0000000, (nw, e.r8(fx() + RVF_BOOT), hex(w(0x580244DC))))
    check(f"M 1 its cost once a boot: {bootc:,} instructions (main, before the scheduler; <= 240,000, ~0.6 ms)",
          bootc <= 240_000, bootc)
    got, hs = watch_targets()
    r.call("rvf_boot", count=40_000_000)
    for h in hs:
        uc.hook_del(h)
    check("M 1 once a boot: a second call writes no target", not got and e.r8(fx() + RVF_BOOT) == 1, len(got))

    # ---- 2 the move
    mv = scenario(boot=True, watch_old=True)
    f = mv["first"]
    check("M 2 after the first core call buffer 6 points at DTCM 0x20014800, buffers 7-10 at SRAM1-3 0x30027c00.. "
          "(32 KB apart), buffers 0-5 and 11 where the constructor put them",
          all(f[k] == v for k, v in MOVED.items()) and all(f[k] == plain["first"][k] for k in WORDS if k not in MOVED)
          and e.r8(fx() + RVF_CORE) == 1, {hex(k): hex(v) for k, v in f.items()})
    check(f"M 2 Plate, Plate -> Room (fade, two clears), Room, Room -> Plate, {len(TYPES)} blocks: L and R bit for bit "
          f"the run with nothing moved ({mv['digest']})", mv["digest"] == plain["digest"], (mv["digest"], plain["digest"]))
    check(f"M 2 after the move no read or write of the five old SDRAM lines ({len(mv['hits'])} accesses)", not mv["hits"],
          [(hex(a), hex(p)) for a, p in mv["hits"][:4]])
    if BASE["m_digest"]:
        check("M 2 ... and the base tree's pinned digest", mv["digest"] == BASE["m_digest"])

    # ---- 3 nothing moves when it may not
    def stock_first():                                   # the stock plate core once, outside bank 2's dispatch
        e.w32(STACK, NR)
        uc.mem_write(IN, struct.pack(f"<{NR}f", *tone(0)))
        e.call(0x08074F50, STATE, IN, OL, OR_, count=20_000_000)
    ref = None

    def stock_ref():
        global ref
        reset()
        stock_first()
        out = hashlib.sha256()
        for b, t in enumerate(TYPES):
            rv_select(t)
            out.update(block(tone(b, TONE[b]))[0])
        return out.hexdigest()[:16]
    ref = stock_ref()
    cases = (
        ("the stock plate core ran first (word 0x17 no longer 0)", dict(boot=True, before=stock_first), ref),
        ("a core call already seen this boot (rvf_core set)",
         dict(boot=True, before=lambda: uc.mem_write(fx() + RVF_CORE, b"\2")), plain["digest"]),
    )
    for name, kw, want in cases:
        s = scenario(**kw)
        check(f"M 3 {name}: nothing moves, output bit for bit the same run unmoved",
              all(s["first"][k] == plain["first"][k] for k in WORDS) and s["digest"] == want, (s["digest"], want))

    def bad_read(at):                                     # one D2 word reads back wrong: the at-th 32-bit read of it
        st = {"n": 0}

        def h(u, acc, ad, sz, v, _):
            st["n"] += 1
            if st["n"] == at:
                u.mem_write(D2_T + 0x1200, b"\xff" * 8)
        return uc.hook_add(UC_HOOK_MEM_READ, h, begin=D2_T + 0x1200, end=D2_T + 0x1207)

    def clock_off():                                      # SRAM1-3's clocks read back off
        return uc.hook_add(UC_HOOK_MEM_READ, lambda u, acc, ad, sz, v, _: u.mem_write(0x580244DC, b"\0\0\0\0"),
                           begin=0x580244DC, end=0x580244DF)
    for name, mk in (("a target word read back wrong (the address pass)", lambda: bad_read(1)),
                     ("a target word read back wrong (the zero pass)", lambda: bad_read(3)),
                     ("SRAM1-3's clocks not on", clock_off)):
        reset()
        h = mk()
        r.call("rvf_boot", count=40_000_000)
        uc.hook_del(h)
        flag = e.r8(fx() + RVF_BOOT)
        out = hashlib.sha256()
        for b, t in enumerate(TYPES):
            rv_select(t)
            out.update(block(tone(b, TONE[b]))[0])
            if b == 0:
                fw = words()
        check(f"M 3 {name}: RVF_BAD, nothing moves, output bit for bit the run unmoved",
              flag == 2 and all(fw[k] == plain["first"][k] for k in WORDS) and out.hexdigest()[:16] == plain["digest"],
              (flag, out.hexdigest()[:16]))
    reset(j3=False)
    got, hs = watch_targets()
    r.call("rvf_boot", count=40_000_000)
    out = hashlib.sha256()
    for b, t in enumerate(TYPES[:20]):
        rv_select(t)
        out.update(block(tone(b, TONE[b]))[0])
        if b == 0:
            fw = words()
    for h in hs:
        uc.hook_del(h)
    check("M 3 no J3 block: the boot step writes no target, nothing moves",
          not got and all(fw[k] == plain["first"][k] for k in WORDS), len(got))

    # ---- 4 cost
    bp, br = BASE["m_plate_cost"] or plain["plate"], BASE["m_room_cost"] or plain["room"]
    check(f"M 4 cost, moved: Plate {mv['plate']:,} / Room {mv['room']:,} instructions a block <= the base's "
          f"{bp:,} / {br:,} + 6 (one compare a block)", mv["plate"] <= bp + 6 and mv["room"] <= br + 6,
          (mv["plate"], mv["room"], bp, br))
    check(f"M 4 cost, not moved (no boot step; on the unit only when the boot step failed or the stock core ran first): "
          f"Plate {plain['plate']:,} / Room {plain['room']:,} <= the base's + 40 (a J3 lookup a block)",
          plain["plate"] <= bp + 40 and plain["room"] <= br + 40, (plain["plate"], plain["room"], bp, br))
del r, e, uc


# ================================================================================================ F: whole firmware
import fwrig  # noqa: E402

PD_PROC, CTOR, CORE = 0x0806A492, 0x08074D1C, 0x08074F50


class Run:
    """fwrig boot (FZ + DN) with the reverb object, the plate's state and every write to the targets recorded"""
    def __init__(self, b2live=True):
        self.rv = self.state = None
        self.tw = []                                      # (stage, address) of target writes
        self.first = None                                 # tw's length at the first core call
        orig = fwrig.Boot.boot
        me = self

        def boot(b):
            u = b.uc
            u.reg_write(UC_ARM_REG_FPSCR, u.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
            u.hook_add(UC_HOOK_CODE, lambda uu, a, sz, _: setattr(me, "rv", uu.reg_read(UC_ARM_REG_R4)),
                       begin=0x08063468, end=0x08063468)
            u.hook_add(UC_HOOK_CODE, lambda uu, a, sz, _: setattr(me, "state", uu.reg_read(UC_ARM_REG_R0)),
                       begin=CTOR, end=CTOR)
            for a, n in TARGETS:
                u.hook_add(UC_HOOK_MEM_WRITE, lambda uu, acc, ad, sz, v, _: me.tw.append((b.stage, ad)),
                           begin=a, end=a + n - 1)

            def core(uu, a, sz, _):
                if me.first is None:
                    me.first = len(me.tw)
            u.hook_add(UC_HOOK_CODE, core, begin=CORE, end=CORE)
            return orig(b)
        fwrig.Boot.boot = boot
        try:
            self.s = fwrig.Sim(fwrig.IMAGE, b2live, {})
        finally:
            fwrig.Boot.boot = orig
        assert self.s.ok, self.s.b.crashes
        self.uc, self.e = self.s.uc, self.s.e

    def w(self, a):
        return self.e.r32(a) & 0xFFFFFFFF

    def j3(self):
        m = self.w(0x38800F70)
        return self.w(m + 0x56800 + 0x3E104)


def fw_run(b2live=True, disable=False):
    R = Run(b2live)
    s, uc = R.s, R.uc
    s.settle(2)
    j3 = R.j3() if b2live else 0
    ready = R.e.r8(j3 + J3_FXEDIT + RVF_BOOT) if b2live else None
    zeroed = all(zero(uc, a, n) for a, n in TARGETS)
    boot_writes = len(R.tw)
    if disable:
        uc.mem_write(j3 + J3_FXEDIT + RVF_BOOT, b"\0")    # the same image with the move off
    old = [(R.w(R.state + 4 * k), LINE) for k in MOVED]
    pool0 = R.w(0x24002E80)
    noise = np.random.default_rng(27)

    def at_line(u, a, sz, _):                             # the pre-delay's input this block: the same noise in every run
        io = u.reg_read(UC_ARM_REG_R1)
        n = R.w(io + 4) or R.w(io)
        p = R.w(io + 8)
        u.mem_write(io + 0x10, b"\0")
        u.mem_write(p, (0.3 * noise.standard_normal(n)).astype("<f4").tobytes())
    uc.hook_add(UC_HOOK_CODE, at_line, begin=PD_PROC, end=PD_PROC)
    hits, hooks, moved_at, out, wds = [], [], None, hashlib.sha256(), None
    store, algs = None, []
    for k in range(160):
        t = R.rv + 0x94                                   # the 60 s countdown running, the reverb on
        uc.mem_write(t + 1, b"\1\0")
        uc.mem_write(t + 0x14, b"\1\1")
        uc.mem_write(t + 0x18, struct.pack("<I", 2_000_000))
        if store and k in (60, 110):
            s.setting(store, 0x198, 1 if k == 60 else 0)  # Type: Room, then Plate again
        assert s.audio_block(), s.b.crashes
        out.update(s.out())
        algs.append(R.w(0x38800A04))                      # fx2.h S->alg: the Type the lines hold
        if store is None and R.first is not None:
            obj = R.w(0x38800B00)
            store = 0x24020088 + 0x2FC0 + ((R.w(obj + 0x18) >> 8) & 0xFF) * 0x18
        if wds is None and R.first is not None:
            wds = {kk: R.w(R.state + 4 * kk) for kk in WORDS}
            moved_at = k
            for a, n in old:
                hooks.append(uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE,
                                         lambda u, acc, ad, sz, v, _: hits.append(ad), begin=a, end=a + n - 1))
    for h in hooks:
        uc.hook_del(h)
    return dict(digest=out.hexdigest()[:16], ready=ready, zeroed=zeroed, boot_writes=boot_writes, tw=R.tw,
                first=R.first, words=wds, hits=hits, pool=(pool0, R.w(0x24002E80)), moved_at=moved_at, store=store,
                rtype=s.setting(store, 0x198) if store else None, algs=algs)


F = fw_run()
pinned("f_digest", F["digest"])
check(f"F boot: the boot step ran in main ({sorted({st for st, _ in F['tw'][:F['boot_writes']]})}), RVF_READY, "
      f"the targets zero", F["ready"] == 1 and F["zeroed"] and F["boot_writes"] == BOOT_WRITES
      and {st for st, _ in F["tw"][:F["boot_writes"]]} == {"main"}, (F["ready"], F["zeroed"], F["boot_writes"]))
check(f"F nothing writes the targets between the boot step and the first core call (block {F['moved_at']})",
      F["first"] == F["boot_writes"], (F["first"], F["boot_writes"]))
wd = F["words"] or {}
check("F the first core call moved the lines (buffer 6 in DTCM, 7-10 in SRAM1-3, 11 in SDRAM)",
      all(wd.get(k) == v for k, v in MOVED.items()) and wd.get(0x2B, 0) >= 0xC0000000, {hex(k): hex(v) for k, v in wd.items()})
check(f"F after the move no read or write of the old SDRAM lines over {160 - (F['moved_at'] or 0)} blocks with the "
      f"reverb running, Plate -> Room -> Plate ({len(F['hits'])} accesses; Type at the end {F['rtype']})",
      not F["hits"] and F["rtype"] == 0 and F["store"] is not None and F["algs"][50] == 0 and F["algs"][100] == 1
      and F["algs"][-1] == 0, (len(F["hits"]), F["algs"][50], F["algs"][100], F["algs"][-1]))
check(f"F stock's DTCM pool at 0x{F['pool'][0]:x} after boot and 0x{F['pool'][1]:x} at the end (below the line at "
      f"0x14800)", F["pool"][0] == F["pool"][1] == 0xEA30, [hex(v) for v in F["pool"]])
G = fw_run(disable=True)
check(f"F the same image with the move off: nothing moves, and the audio out is bit for bit the moved run's "
      f"({F['digest']})", G["words"] and all(G["words"][k] >= 0xC0000000 for k in MOVED) and G["digest"] == F["digest"],
      (G["digest"], F["digest"]))
if BASE["f_digest"]:
    check("F ... and the base tree's pinned digest", F["digest"] == BASE["f_digest"], (F["digest"], BASE["f_digest"]))
N = fw_run(b2live=False)
pinned("f_nob2_digest", N["digest"])
check(f"F without bank 2: no target written from reset on ({len(N['tw'])} writes), the lines stay in SDRAM",
      not N["tw"] and N["words"] and all(N["words"][k] >= 0xC0000000 for k in SDRAM_BUFS), len(N["tw"]))
if BASE["f_nob2_digest"]:
    check(f"F without bank 2: the audio out bit for bit the base tree's ({N['digest']})",
          N["digest"] == BASE["f_nob2_digest"], (N["digest"], BASE["f_nob2_digest"]))

print(f"{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
