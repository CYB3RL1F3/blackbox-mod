"""LIVE REC takes in preset.xml (liverec_xml.c, bank 2; liverec.h; reached through seqpage.c's sx_src_name_b2 /
sx_src_code_b2, rename_thunk.S's stubs, savexml.c's modsources and the loader's two readers).

Run real, the whole firmware under Unicorn (fwrig.Sim), once with bank 2 live and once with it erased. The lanes and the
pool are written as liverec.h lays them out. Where the tree still has the scaffold's engine stub (lr_state() gives 0),
the four engine calls this part uses (lr_state, lr_pool, lr_lane_of, lr_lane_load) are stood in for by hooks that keep
INTERFACE.md's contract (the pool from the permanent allocator, a fresh LR_LOADED lane with gen + 1, the lanes freed
before a load as the audio tick's LR_L_ACK does); with the real engine merged, the real ones run.
Checked, bank 2 live:
  - the format: random takes (1 and 2 loops, any start, 1..LR_CAP events, every kind of float but Inf / NaN, the
    worst case at LR_RAW_MAX) are written exactly as a reference encoder of INTERFACE.md's bytes writes them
    ("lv" + base64url, a "'" after every 448 characters) and read back into a fresh lane with the same loops, bind,
    len, start, count and the same events bit for bit; that lane writes the same string again;
  - a lane on a spare buffer is read from that buffer; a slot with no take, a NOLANE code and a stale generation are
    written "lv"; "lv" loads as an empty lane; no free lane -> LR_CODE_NOLANE;
  - corrupt, truncated and garbage names (each rule of the format broken alone, the sum, the length, bad characters)
    give an empty lane, never a crash, and never a read past the name's 0;
  - a whole-firmware save of 16 lanes at LR_RAW_MAX (plus "lv" slots): each src as the reference, every run Print gets
    under 0x200 characters, and the heap (FUN_08044404) is never called while it saves; the load restores the 16
    takes exactly and a second save is byte-identical; the load heap's low point is measured (R9);
  - a pad COPY / PASTE (stock's 0x29 / 0x2a) keeps the take on both pads through save -> load (two lanes, same take);
    before any save the copy gets a lane of its own with the take (its setup sent again: the engine plays it), so a
    Clear on it, or the original's slot changed, never reaches the other; the original's lane goes over to the copy if
    the original lets go of it first; the original's code asked for the copy's slot reads "no lane"; the copy's take is
    every event of the original's (over garbage buffers) and its engine side starts fresh (over a lane an earlier take
    left); a Clear or a new take on the original in the frames after the PASTE never reaches the copy (2.6);
  - no LREC used since the boot: GUI frames, disk passes and audio blocks take no pool;
  - a project without LREC: lr_xml_name / lr_xml_code never run in its save or load, and save -> load -> save is
    byte-identical;
  - cost: one worst-case take written and read under a ceiling of instructions.
Bank 2 erased: "lv..." and "lv" load as none (the loader drops the slot, as any unknown name), an LREC code saves
with no src (as stock's name table has none), the other slots as stock.
NOT run here: the engine's side (REC, capture, commit, the load's LR_L_REQ / ACK cancel): test_liverec.py.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import base64
import random
import re
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from unicorn.arm_const import UC_ARM_REG_SP

import fwrig
from emu import RET

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
J3_PTR = 0x56800 + 0x3E104
J3_STEPMOD = 0x40 + 0x8F0 + 0xC0 + 0x140 + 0x2E0 + 0x3200          # j3.h
J3_LREC = J3_STEPMOD - 0x400 - 0x200 - 0x600 - 0x100                # J3_EUCLID, J3_RTUI, J3_RTPLAY, then J3_LREC
LR_GATE_AT = 0x40 + 0x8F0 + 0xC0 + 0x140 + 14                       # J3_FXS + 14: struct fxs lr_gate (fxsend.c)
LANES, CAP, BUFS, XBUF, RAW_MAX, SEP = 16, 384, 20, 4096, 3000, 448
LANE0, EV0 = 0x20, 0x20 + 16 * 128
POOL_BYTES = EV0 + BUFS * CAP * 8 + XBUF                            # 67,616
FREE, LOADED, BOUND = 0, 1, 2
EMPTY, TAKE = 0, 1
NOLANE = 0x203F
HEAP_ALLOC, PERM_ALLOC, HEAP_PTR, PERM_PTR = 0x08044404, 0x0804436C, 0x24000088, 0x2400008C
NAMEBUF = 0x6F000000
RES = 0x11
ENC_CEIL, DEC_CEIL = 200_000, 200_000
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


def code(lane, gen):
    return 0x2000 | (gen & 0x7F) << 6 | lane


# ---- the reference encoder (INTERFACE.md section 7) ----
def varint(v):
    out = b""
    while v >= 0x80:
        out += bytes([v & 0x7F | 0x80])
        v >>= 7
    return out + bytes([v])


def zz(d):
    d = (d + 0x80000000) % 0x100000000 - 0x80000000
    return ((d << 1) ^ (d >> 31)) & 0xFFFFFFFF


def raw_of(loops, bind, ln, start, evs, ver=0x10, fix=None):
    b = bytes([ver | loops, bind]) + varint(ln) + varint(start) + varint(len(evs))
    pp = pb = 0
    for pos, bits in evs:
        b += varint(pos - pp) + varint(zz(bits - pb))
        pp, pb = pos, bits
    return b + struct.pack("<H", (sum(b) + (fix or 0)) & 0xFFFF)


def src_of(raw):
    t = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    return "lv" + "'".join(t[k:k + SEP] for k in range(0, len(t), SEP))


def rand_bits(rng):
    k = rng.random()
    if k < 0.1:
        return rng.choice([0, 0x80000000, 0x00000001, 0x807FFFFF, 0x7F7FFFFF, 0xFF7FFFFF, 0x3F800000, 0xBF800000])
    if k < 0.6:
        return struct.unpack("<I", struct.pack("<f", rng.uniform(-2.0, 2.0)))[0]
    return rng.getrandbits(1) << 31 | rng.randrange(0, 0xFF) << 23 | rng.getrandbits(23)


def rand_take(rng, worst=False):
    loops = rng.choice([1, 2])
    ln = rng.choice([1, 2, 96, 3840, 7680, 15360, 61440, 1 << 30]) if not worst else rng.choice([61440, 1 << 30])
    total = loops * ln
    start = rng.randrange(total)
    bind = rng.randrange(17)
    n = CAP if worst else rng.choice([1, 2, 3, rng.randrange(1, CAP + 1)])
    evs, pos, bits = [], 0, 0
    for i in range(n):
        if i:
            pos = min(total - 1, pos + (rng.randrange(0, total // 64 + 2) if not worst else rng.randrange(total // 400 + 1)))
        bits = rand_bits(rng)
        cand = evs + [(pos, bits)]
        if len(raw_of(loops, bind, ln, start, cand)) > RAW_MAX:
            break
        evs = cand
    return loops, bind, ln, start, evs


# ---- the unit ----
def project(booted, srcs):
    """the booted project with pad (r, c)'s Res slot 0 = srcs[r * 4 + c] (None: no slot), as written by the loader's
    input; lfo2 on slot 1 of every pad that has one"""
    x = booted.decode("utf-8")
    for p, s in enumerate(srcs):
        if s is None:
            continue
        m = re.search(rf'<cell row="{p // 4}" column="{p % 4}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        i = m.group(1)
        x = x.replace(m.group(0), m.group(0) + f'{i}<modsource dest="res" src="{s}" slot="0" amount="500"/>\n'
                                               f'{i}<modsource dest="res" src="lfo2" slot="1" amount="-300"/>\n')
    return x.encode("utf-8")


class Unit:
    def __init__(self, b2live):
        self.s = s = fwrig.Sim(fwrig.IMAGE, b2live, {"s0.wav": fwrig.wav16(96000, seed=1)})
        assert s.ok, s.b.crashes
        self.e, self.uc = s.e, s.uc
        self.uc.mem_map(NAMEBUF, 0x10000)
        ran, one, self.booted = s.save_project()
        assert ran and one
        s.settle(5)
        self.b2 = b2live
        self.real = False
        if b2live:
            ok, st = s.call(self.e.sym["lr_state"], on="gui")
            self.real = ok and st != 0
            if not self.real:
                self._stand_in()
            self.st = self.j3() + J3_LREC
            if self.real:
                assert st == self.st, (hex(st), hex(self.st))
                # no LREC use yet: GUI frames (the MOD page with its 18-row Source list, the Pads screen), disk passes
                # and audio blocks take no pool (lr_frame returns at once without one; only lr_pick / lr_lane_load
                # take it)
                perm0 = self.r32(PERM_PTR)
                for scr in (0x13, 2):
                    s.call(0x0809EAEC, APP, scr, 0, 0, on="gui")
                    for _ in range(20):
                        assert s.step(gui=True), s.b.crashes
                self.idle = (self.r32(self.st), self.r32(PERM_PTR) - perm0)
                ok, pool = s.call(self.e.sym["lr_pool"], 1, on="gui")
            else:
                ok, pool = s.call(PERM_ALLOC, POOL_BYTES, 1, on="gui")
                self.w32(self.st, pool)
            assert ok and pool, "no pool"
            self.pool = pool

    def j3(self):
        return self.e.r32((self.e.r32(0x38800F70) & 0xFFFFFFFF) + J3_PTR) & 0xFFFFFFFF

    def r32(self, a):
        return self.e.r32(a) & 0xFFFFFFFF

    def w32(self, a, v):
        self.e.w32(a, v)

    # -- the engine's four calls, while the tree has the scaffold's stub (INTERFACE.md sections 4 and 6) --
    def _stand_in(self):
        e = self.e
        e.stubs[e.sym["lr_state"]] = lambda: e.ret(self.st)
        e.stubs[e.sym["lr_pool"]] = lambda: e.ret(self.r32(self.st))
        e.stubs[e.sym["lr_lane_of"]] = lambda: e.ret(self._lane_of(e.arg(0)))
        e.stubs[e.sym["lr_lane_load"]] = lambda: e.ret(self._lane_load() & 0xFFFFFFFF)

    def _lane_of(self, c):
        k = c & 0x3F
        if (c & 0xE000) != 0x2000 or k >= LANES or not self.pool:
            return 0
        a = self.lane(k)
        gen, bound = self.uc.mem_read(a + 8, 2)
        return a if bound != FREE and gen & 0x7F == (c >> 6) & 0x7F else 0

    def _lane_load(self):
        for k in range(LANES):
            a = self.lane(k)
            gen, bound = self.uc.mem_read(a + 8, 2)
            if bound == FREE:
                self.uc.mem_write(a + 8, bytes([(gen + 1) & 0x7F, LOADED]))
                self.uc.mem_write(a + 16, b"\0")
                self.uc.mem_write(a + 28, struct.pack("<HH", k, 0))
                self.w32(self.st + 4, self.r32(self.st + 4) | 1 << k)
                return k
        return -1

    def free_all(self, keep=()):
        """every lane but `keep` FREE, gen + 1, no take: what the audio tick does at LR_L_REQ and the GUI at a free"""
        for k in range(LANES):
            if k in keep:
                continue
            a = self.lane(k)
            gen = self.uc.mem_read(a + 8, 1)[0]
            self.uc.mem_write(a + 8, bytes([(gen + 1) & 0x7F, FREE]))
            self.uc.mem_write(a + 16, b"\0")
            self.uc.mem_write(a + 30, b"\0\0")
            self.w32(self.st + 4, self.r32(self.st + 4) & ~(1 << k))

    def scribble(self, keep_buf):
        """garbage over every event buffer but keep_buf (so a decode that wrote nothing cannot pass)"""
        for b in range(BUFS):
            if b != keep_buf:
                self.uc.mem_write(self.pool + EV0 + b * CAP * 8, bytes([0xA5]) * (CAP * 8))

    # -- lanes --
    def lane(self, k):
        return self.pool + LANE0 + k * 128

    def lane_get(self, k):
        a = self.lane(k)
        b = bytes(self.uc.mem_read(a, 40))
        gen, bound, slot, ccm, owner, target, take, loops, bind, ui, ln, start, buf, count, serial = \
            struct.unpack_from("<BBBBHHBBBBIIHHI", b, 8)
        evs = [struct.unpack_from("<II", self.uc.mem_read(self.pool + EV0 + (buf * CAP + i) * 8, 8)) for i in range(count)] \
            if buf < BUFS else []
        return dict(gen=gen, bound=bound, take=take, loops=loops, bind=bind, len=ln, start=start, buf=buf, count=count,
                    serial=serial, evs=evs)

    def lane_put(self, k, take, gen=None, buf=None, owner=0x100, target=RES, slot=0, serial=None):
        """a committed take (or none) in lane k, bound to (owner, target, slot)"""
        a = self.lane(k)
        old = self.lane_get(k)
        gen = old["gen"] if gen is None else gen
        if buf is None:
            buf = old["buf"] if self.real and old["buf"] < BUFS else k
        serial = old["serial"] + 1 if serial is None else serial
        if take:
            loops, bind, ln, start, evs = take
        else:
            loops, bind, ln, start, evs = 1, 0, 0, 0, []
        self.uc.mem_write(a, struct.pack("<I", 0x4C520000 | k))
        self.uc.mem_write(a + 8, struct.pack("<BBBBHHBBBBIIHHI", gen, BOUND, slot, 0, owner, target, TAKE if take else EMPTY,
                                             loops, bind, 0, ln, start, buf, len(evs), serial))
        for i, (pos, bits) in enumerate(evs):
            self.uc.mem_write(self.pool + EV0 + (buf * CAP + i) * 8, struct.pack("<II", pos, bits))
        self.w32(self.st + 4, self.r32(self.st + 4) | 1 << k)
        if self.real:      # as lr_pick / lr_lane_load set it with a lane in use: the audio tick runs (liverec_eng.c LR_GATE)
            self.uc.mem_write(self.j3() + LR_GATE_AT, struct.pack("<H", 1))
        return code(k, gen)

    # -- the calls --
    def name(self, c):
        ok, r = self.s.call(self.e.sym["sx_src_name"], c, on="disk")
        assert ok, self.s.b.crashes
        return bytes(self.uc.mem_read(r, XBUF + 16)).split(b"\0")[0].decode() if r else None

    def from_name(self, n, after=b"lvAAAA" * 8):
        self.uc.mem_write(NAMEBUF, n.encode() + b"\0" + after)
        lo = NAMEBUF + len(n) + 1
        past = []
        h = self.uc.hook_add(UC_HOOK_MEM_READ, lambda uc, acc, a, size, v, u: past.append(a), begin=lo, end=lo + len(after) - 1)
        ok, r = self.s.call(self.e.sym["sx_src_code"], NAMEBUF, on="disk")
        self.uc.hook_del(h)
        assert ok, self.s.b.crashes
        return r & 0xFFFF, past

    def count_ins(self, fn, *args):
        n = [0]
        h = self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, size, u: n.__setitem__(0, n[0] + 1))
        ok, r = self.s.call(fn, *args, on="disk")
        self.uc.hook_del(h)
        assert ok
        return n[0]

    def load(self, xml, low=None):
        if self.b2 and not self.real:
            self.free_all()               # the real engine frees them itself (LR_L_REQ -> LR_L_ACK)
        pre = None
        if self.b2 and self.real:
            # The decoder waits for the audio task's answer to the load (lr_lane_load: LR_L_REQ until the tick cancels,
            # frees the lanes and answers LR_L_ACK). On the unit the audio task (priority 3) preempts the disk task
            # there; fwrig switches tasks only at the RTOS's yields, so while the disk task is inside lr_lane_load with
            # LR_L_REQ pending, it yields at each instruction and an audio block runs, as the RTOS would let it.
            import subprocess
            lo = self.e.sym["lr_lane_load"] & ~1
            hi = lo + next(int(f[1], 16) for f in (l.split() for l in subprocess.run(
                ["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines())
                if len(f) == 4 and f[3] == "lr_lane_load")
            pre = self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, size, u: self.s._yield() if self.s.running == "disk" and
                                   uc.mem_read(self.st + 9, 1)[0] == 1 else None, begin=lo, end=hi - 1)
        h = None
        if low is not None:
            low.append(self.r32(HEAP_PTR) - self.r32(PERM_PTR))
            h = self.uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc, acc, a, size, v, u: low.append(
                (v & 0xFFFFFFFF) - self.r32(PERM_PTR)), begin=HEAP_PTR, end=HEAP_PTR + 3)
        assert self.s.request_load(xml)[0]
        for k in range(60):
            assert self.s.step(gui=k % 3 == 0), self.s.b.crashes
        if h is not None:
            self.uc.hook_del(h)
        if pre is not None:
            self.uc.hook_del(pre)

    def save(self, heap=None):
        h = None
        if heap is not None:
            h = self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, size, u: heap.append(a), begin=HEAP_ALLOC, end=HEAP_ALLOC + 1)
        self.s.call(0x08090704, self.r32(fwrig.DISK_OBJ + 0x2BC), APP + 0x1840)
        ran, one, x = self.s.save_project()
        if h is not None:
            self.uc.hook_del(h)
        assert ran and one
        return x

    def mods(self, p):
        cl = APP + 0x1840 + (p // 4) * 0xF0 + (p % 4) * 0x30
        a, n = self.r32(cl + 0x10), self.e.r16(cl + 0x14)
        return [struct.unpack("<iHHh", bytes(self.uc.mem_read(a + 12 * i, 10))) for i in range(n)]

    def set_src(self, p, dest, slot, c):
        cl = APP + 0x1840 + (p // 4) * 0xF0 + (p % 4) * 0x30
        a, n = self.r32(cl + 0x10), self.e.r16(cl + 0x14)
        for i in range(n):
            am, s_, d, sl = struct.unpack("<iHHh", bytes(self.uc.mem_read(a + 12 * i, 10)))
            if d == dest and sl == slot:
                self.uc.mem_write(a + 12 * i + 4, struct.pack("<H", c))
                return True
        return False

    def tcall(self, fn, *args, count=60_000_000):
        """a GUI-task call that may wait on the engine: an audio block runs at each of its yields (test_seqpage.py)"""
        s, uc = self.s, self.uc
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        pc, skip = fn, False
        for _ in range(200):
            s.running, s.yielded, s.skip_yield = "gui", False, skip
            uc.emu_start(pc | 1, RET, count=count)
            s.running = None
            pc = uc.reg_read(UC_ARM_REG_PC)
            if not s.yielded:
                break
            ctx = uc.context_save()
            assert s.audio_block(), s.b.crashes
            uc.context_restore(ctx)
            skip = True
        assert pc == RET, (hex(fn), hex(pc))
        r = uc.reg_read(UC_ARM_REG_R0)
        uc.context_restore(saved)
        return r

    def msg(self, mid, cell):
        """a GUI message to the app (FUN_080a1718), as a button sends it (test_storecopy.py)"""
        self.uc.mem_write(SCRATCH + 0xA00, struct.pack("<HHIHHIII", mid, 0, 0x080CFBA4, cell, 0, 0, 0, 0))
        self.tcall(0x080A1718, APP, SCRATCH + 0xA00)


def take_of(lg):
    return lg["loops"], lg["bind"], lg["len"], lg["start"], [tuple(ev) for ev in lg["evs"]]


def src_vals(x):
    """pad p's Res slot 0 src (p = row * 4 + col), None where it has no LREC one"""
    out = [None] * 16
    for r, c, body in re.findall(r'<cell row="(\d)" column="(\d)" layer="0"[^>]*>(.*?)</cell>', x.decode(), re.S):
        m = re.search(r'<modsource dest="res" src="(lv[^"]*)" slot="0" amount="500"/>', body)
        if m and int(r) < 4 and int(c) < 4:
            out[int(r) * 4 + int(c)] = m.group(1)
    return out


rng = random.Random(0x4C524543)

# ================================================================ bank 2 live
u = Unit(True)
print(f"(engine: {'the real liverec_eng.c' if u.real else 'stood in for (scaffold stub)'}; pool {u.pool:#x})")
if u.real:
    check("no LREC used since the boot: 40 GUI frames (MOD page, Pads screen), their disk passes and audio blocks take "
          "no pool (lr_state's pool 0, the permanent allocator unmoved)", u.idle == (0, 0), u.idle)

# ---- the format, one lane at a time ----
takes = [rand_take(rng) for _ in range(100)] + [rand_take(rng, worst=True) for _ in range(12)]
takes += [(1, 0, 1, 0, [(0, 0)]), (2, 16, 1 << 30, (2 << 30) - 1, [(0, 0x7F7FFFFF), ((2 << 30) - 1, 0xFF7FFFFF)]),
          (1, 3, 3840, 3839, [(k * 10, 0x3F800000 + k) for k in range(CAP)])]
bad_name, bad_trip, bad_again, worst_raw, ser = [], [], [], 0, []
for t in takes:
    raw = raw_of(*t)
    worst_raw = max(worst_raw, len(raw))
    u.free_all()
    c = u.lane_put(0, t)
    n = u.name(c)
    if n != src_of(raw):
        bad_name.append((t[:4], len(t[4]), n[:40] if n else n, src_of(raw)[:40]))
        continue
    u.scribble(u.lane_get(0)["buf"])     # lane 0 stays bound: the decode gets another lane and another buffer
    c2, past = u.from_name(n)
    k = c2 & 0x3F
    lg = u.lane_get(k) if k < LANES else None
    if not lg or k == 0 or (c2 & 0xE000) != 0x2000 or (c2 >> 6) & 0x7F != lg["gen"] & 0x7F or lg["take"] != TAKE or \
            take_of(lg) != (t[0], t[1], t[2], t[3], list(t[4])) or past:
        bad_trip.append((t[:4], len(t[4]), hex(c2), lg and take_of(lg)[:4], past[:2]))
        continue
    if u.name(c2) != n:
        bad_again.append(t[:4])
check(f"{len(takes)} takes (1 / 2 loops, any start, 1..{CAP} events, every finite float; worst raw {worst_raw} B <= "
      f"{RAW_MAX}) are written exactly as INTERFACE.md's bytes in base64url, a \"'\" after every {SEP} characters",
      not bad_name and worst_raw >= RAW_MAX - 12, bad_name[:3])
check("... read back into a fresh lane (its code, gen and LR_TAKE): same loops, bind, len, start, count and events, "
      "bit for bit, reading nothing past the name's 0", not bad_trip, bad_trip[:3])
check("... and that lane writes the same string again (byte-exact round trip)", not bad_again, bad_again[:3])

# a spare buffer, no take, NOLANE, stale gen
if not u.real:
    u.free_all()
    t = takes[5]
    c = u.lane_put(2, t, buf=17)
    check("a lane whose take sits in a spare buffer (17) is written from that buffer", u.name(c) == src_of(raw_of(*t)))
u.free_all()
c = u.lane_put(1, None)
st = u.lane_get(1)
check("written \"lv\": a slot with no take, the NOLANE code 0x203f, a stale generation, a lane past 15",
      u.name(c) == "lv" and u.name(NOLANE) == "lv" and u.name(code(1, st["gen"] + 1)) == "lv" and u.name(0x2010) == "lv",
      (u.name(c), u.name(NOLANE)))
u.free_all()
c2, past = u.from_name("lv")
lg = u.lane_get(c2 & 0x3F) if (c2 & 0x3F) < LANES else None
check("\"lv\" loads as a fresh empty lane (its code, LR_LOADED or bound, LR_EMPTY, 0 events)",
      lg is not None and lg["take"] == EMPTY and lg["count"] == 0 and lg["bound"] != FREE and
      (c2 >> 6) & 0x7F == lg["gen"] & 0x7F and not past, (hex(c2), lg))

# corrupt names
good = takes[7]
loops, bind, ln, start, evs = good
G = raw_of(*good)
S = src_of(G)
NAN, INF = 0x7FC00000, 0x7F800000
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
R0, R1, R2 = (next(raw_of(*t) for t in takes if len(raw_of(*t)) % 3 == m) for m in (0, 1, 2))
bad = {
    "one character": "lvA",
    "a lone last character": src_of(R0) + "A",
    "a bad character (=)": S[:10] + "=" + S[11:],
    "a bad character (+)": S[:10] + "+" + S[11:],
    "a bad character (/)": S[:10] + "/" + S[11:],
    "a space": S[:10] + " " + S[11:],
    "a non-ASCII byte": S[:10] + "\u00e9" + S[11:],
    "the sum off by one": src_of(raw_of(*good, fix=1)),
    "truncated by 1": S[:-1],
    "truncated by 4": S[:-4],
    "truncated to the header": S[:12],
    "version 2": src_of(raw_of(*good, ver=0x20)),
    "loops 0": src_of(raw_of(0, bind, ln, 0, [(0, 0)])),
    "loops 3": src_of(raw_of(3, bind, ln, start, evs)),
    "bind 17": src_of(raw_of(loops, 17, ln, start, evs)),
    "len 0": src_of(raw_of(1, 0, 0, 0, [(0, 0)])),
    "len 2^30 + 1": src_of(raw_of(1, 0, (1 << 30) + 1, 0, [(0, 0)])),
    "start = loops x len": src_of(raw_of(1, 0, 100, 100, [(0, 0)])),
    "count 0": src_of(raw_of(1, 0, 100, 0, [])),
    "count 385": src_of(raw_of(1, 0, 4000, 0, [(k, 0) for k in range(CAP + 1)])),
    "event 0 not at 0": src_of(raw_of(1, 0, 100, 0, [(1, 0)])),
    "an event at loops x len": src_of(raw_of(1, 0, 100, 0, [(0, 0), (100, 5)])),
    "a NaN hand": src_of(raw_of(1, 0, 100, 0, [(0, 0), (5, NAN)])),
    "an Inf hand": src_of(raw_of(1, 0, 100, 0, [(0, INF)])),
    "a byte after the events": src_of(G[:-2] + b"\0" + struct.pack("<H", sum(G[:-2]) & 0xFFFF)),
    "a byte missing": src_of(G[:-3] + struct.pack("<H", sum(G[:-3]) & 0xFFFF)),
    "a 6-byte varint": src_of(bytes([0x11, 0, 0xE4, 0x80, 0x80, 0x80, 0x80, 0x00, 0, 1, 0, 0]) +
                              struct.pack("<H", sum(bytes([0x11, 0, 0xE4, 0x80, 0x80, 0x80, 0x80, 0x00, 0, 1, 0, 0])) & 0xFFFF)),
    "a 5th varint byte over 0x0f": src_of(bytes([0x11, 0, 0x80, 0x80, 0x80, 0x80, 0x10, 0, 1, 0, 0]) +
                                          struct.pack("<H", sum(bytes([0x11, 0, 0x80, 0x80, 0x80, 0x80, 0x10, 0, 1, 0, 0])) & 0xFFFF)),
    "bits left in the last character (1 byte)": src_of(R1)[:-1] + B64[B64.index(src_of(R1)[-1]) | 1],
    "bits left in the last character (2 bytes)": src_of(R2)[:-1] + B64[B64.index(src_of(R2)[-1]) | 1],
    "4 KB of base64 garbage": "lv" + "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
                                             for _ in range(4096)),
    "only separators": "lv" + "'" * 600,
}
# the long one must really be longer than LR_RAW_MAX and sorted: rebuild it as one
evl, pos = [], 0
for k in range(CAP):
    evl.append((pos, (k * 0x9E3779B1) & 0x7F7FFFFF))
    pos += 0x100000
bad["longer than LR_RAW_MAX (sum right)"] = src_of(raw_of(1, 0, 1 << 30, 0, evl))
assert len(raw_of(1, 0, 1 << 30, 0, evl)) > RAW_MAX
wrong = []
for what, n in bad.items():
    u.free_all()
    c2, past = u.from_name(n)
    k = c2 & 0x3F
    lg = u.lane_get(k) if k < LANES else None
    if not lg or lg["take"] != EMPTY or lg["count"] != 0 or past or (c2 >> 6) & 0x7F != lg["gen"] & 0x7F:
        wrong.append((what, hex(c2), lg and (lg["take"], lg["count"]), past[:1]))
check(f"{len(bad)} corrupt / truncated / garbage names (each rule broken alone) load as an empty lane, no crash, "
      "nothing read past the 0", not wrong, wrong[:4])

# no free lane
if not u.real:
    for k in range(LANES):
        u.uc.mem_write(u.lane(k) + 9, bytes([LOADED]))
else:
    for k in range(LANES):
        u.lane_put(k, None)
c2, _ = u.from_name(S)
check("no free lane: LR_CODE_NOLANE (0x203f)", c2 == NOLANE, hex(c2))

# cost
u.free_all()
wt = max(takes[-15:-3], key=lambda t: len(raw_of(*t)))
c = u.lane_put(0, wt)
ne = u.count_ins(u.e.sym["sx_src_name"], c)
wn = u.name(c)
u.free_all()
u.uc.mem_write(NAMEBUF, wn.encode() + b"\0")
nd = u.count_ins(u.e.sym["sx_src_code"], NAMEBUF)
check(f"cost of the worst-case take ({len(raw_of(*wt))} B, {len(wn)} characters): written in {ne:,} instructions "
      f"(ceiling {ENC_CEIL:,}), read in {nd:,} (ceiling {DEC_CEIL:,})", ne <= ENC_CEIL and nd <= DEC_CEIL)

# ---- a project without LREC: never entered, byte-identical round trip ----
entered = []
hooks = [u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, size, v: entered.append(a), begin=u.e.sym[f], end=u.e.sym[f] + 1)
         for f in ("lr_xml_name", "lr_xml_code")]
p0 = project(u.booted, ["lfo3", "seq13g5", None, "lfo2"] * 4)
u.load(p0)
x0 = u.save()
u.load(x0)
x0b = u.save()
for h in hooks:
    u.uc.hook_del(h)
check(f"a project without LREC (LFO / SEQ slots on 12 pads): lr_xml_name / lr_xml_code never run in its save or load, "
      f"and save -> load -> save is byte-identical ({len(x0)} B)", not entered and x0 == x0b and b'src="lv' not in x0,
      (len(entered), len(x0), len(x0b)))

# ---- whole firmware: 16 lanes at the worst case, saved, loaded, saved ----
p1 = project(u.booted, ["lfo3"] * 16)
u.load(p1)
u.free_all()
worst = [rand_take(rng, worst=True) for _ in range(16)]
codes = []
for p in range(16):
    c = u.lane_put(p, worst[p], owner=0x100 + p, target=RES, slot=0)
    codes.append(c)
    assert u.set_src(p, RES, 0, c), u.mods(p)
heap = []
x1 = u.save(heap=heap)
vals = src_vals(x1)
want = [src_of(raw_of(*t)).replace("'", "&apos;") for t in worst]
runs = [len(r) for v in vals if v for r in v.split("&apos;")]
check(f"saved: 16 src=\"lv...\" exactly as the reference ({sum(len(v or '') for v in vals):,} characters, raw "
      f"{min(len(raw_of(*t)) for t in worst)}..{max(len(raw_of(*t)) for t in worst)} B each), the separator as &apos;",
      vals == want, (len(vals), [v[:20] for v in vals[:2]], [w[:20] for w in want[:2]]))
check(f"saved: every run Print gets is under 0x200 characters (longest {max(runs) if runs else 0})",
      runs and max(runs) < 0x200)
check("saved: the heap (FUN_08044404) is never called while the 16 full takes are written", not heap, len(heap))
low_lv, low_take = [], []
xlv = re.sub(rb'src="lv[^"]*"', b'src="lv"', x1)       # the same file, every take "lv"
u.load(xlv, low=low_lv)
u.load(x1, low=low_take)
got = []
for p in range(16):
    m = [c for a, c, d, sl in u.mods(p) if d == RES and sl == 0]
    lg = u.lane_get(m[0] & 0x3F) if m and (m[0] & 0xE000) == 0x2000 and (m[0] & 0x3F) < LANES else None
    got.append(lg is not None and lg["take"] == TAKE and take_of(lg) == (worst[p][0], worst[p][1], worst[p][2], worst[p][3],
                                                                         list(worst[p][4])))
check("loaded: the 16 pads' Res slot 0 hold LREC codes whose lanes have the 16 takes, every event bit for bit",
      all(got), got)
x2 = u.save()
check(f"load -> save again: a byte-identical preset.xml ({len(x1):,} B)", x2 == x1, (len(x1), len(x2)))
d = min(low_lv) - min(low_take)
print(f"  R9: SDRAM left at the load's low point: the file with 16 x \"lv\" ({len(xlv):,} B) {min(low_lv):,} B, with the "
      f"16 worst-case takes ({len(x1):,} B) {min(low_take):,} B: the takes cost {d:,} B of load heap for "
      f"{len(x1) - len(xlv):,} B more XML ({d / (len(x1) - len(xlv)):.2f}x)")
check("R9: 16 worst-case takes cost at most 3x their XML in load heap, and the project loads with 256 KB still free",
      min(low_take) >= 0x40000 and d <= 3 * (len(x1) - len(xlv)), (min(low_take), d))

# ---- pad COPY / PASTE ----
u.load(project(u.booted, ["lfo3"] * 16))
u.free_all()
t = worst[3]
c = u.lane_put(0, t, owner=0x100, target=RES, slot=0)
assert u.set_src(0, RES, 0, c)
assert u.set_src(2, RES, 1, NOLANE)
u.tcall(0x0809EAEC, APP, 2, 0, 0)       # the Pads screen
for _ in range(2):
    assert u.s.step()
u.msg(0x29, 0x00)            # COPY pad (0, 0)
u.msg(0x2A, 0x11)            # PASTE on pad (1, 1)
for _ in range(4):
    assert u.s.step()
m5 = [c_ for a, c_, d, sl in u.mods(5) if d == RES and sl == 0]
x3 = u.save()
v3 = src_vals(x3)
ref = src_of(raw_of(*t)).replace("'", "&apos;")
check("pad COPY (0, 0) -> PASTE (1, 1): pad (1, 1)'s Res slot 0 is LREC, and the save writes the take on both pads",
      m5 and (m5[0] & 0xE000) == 0x2000 and v3[0] == ref and v3[5] == ref and v3.count(ref) == 2,
      (m5, [v and v[:16] for v in v3]))
check("a NOLANE slot (pad (0, 2) slot 1) saves as src=\"lv\"",
      re.search(r'<cell row="0" column="2" layer="0"[^>]*>.*?<modsource dest="res" src="lv" slot="1" amount="-300"/>.*?</cell>',
                x3.decode(), re.S) is not None)
u.load(x3)
ca = [c_ for a, c_, d, sl in u.mods(0) if d == RES and sl == 0]
cb = [c_ for a, c_, d, sl in u.mods(5) if d == RES and sl == 0]
la = u.lane_get(ca[0] & 0x3F) if ca and (ca[0] & 0x3F) < LANES else None
lb = u.lane_get(cb[0] & 0x3F) if cb and (cb[0] & 0x3F) < LANES else None
tt = (t[0], t[1], t[2], t[3], list(t[4]))
check("... loaded: two lanes (one per pad), each with the take, bit for bit",
      la and lb and (ca[0] & 0x3F) != (cb[0] & 0x3F) and take_of(la) == tt and take_of(lb) == tt and
      la["buf"] != lb["buf"], (ca, cb))


# ---- the pasted copy before any save: a lane of its own (liverec_eng.c lr_frame), the original's changes never reach it
def lle(k):
    """lane k's engine side (liverec_eng.c struct lle at + 40): sowner, starget, sslot, kind"""
    a = u.lane(k) + 40
    return struct.unpack("<HHBB", bytes(u.uc.mem_read(a + 74, 6)))


def att():
    return u.r32(u.st + 24)                  # struct lre att (lr_state.eng): lanes attached to a parameter


ANCHOR_NONE = 1 << 62                         # liverec_eng.c: a take the engine has not played yet


def stale(k):
    """lane k's engine side as a lane that played a take leaves it (liverec_eng.c struct lle at + 40): its anchor, its
    playback cursor, its pass, a hand reference"""
    a = u.lane(k) + 40
    u.uc.mem_write(a, struct.pack("<q", 123456789))
    u.uc.mem_write(a + 56, struct.pack("<f", 0.75))
    u.uc.mem_write(a + 64, struct.pack("<H", 7))
    u.uc.mem_write(a + 81, bytes([1, 1]))


def fresh(k):
    a = u.lane(k) + 40
    return (struct.unpack("<q", bytes(u.uc.mem_read(a, 8)))[0], u.e.r16(a + 64), u.uc.mem_read(a + 82, 1)[0])


def paste(pre=None):
    u.load(project(u.booted, ["lfo3"] * 16))
    u.free_all()
    c0 = u.lane_put(0, t, owner=0x100, target=RES, slot=0)
    u.scribble(u.lane_get(0)["buf"])         # every other buffer garbage: the copy must write each of its events
    for k in range(1, LANES):
        stale(k)                             # every other lane's engine side left by an earlier take
    assert u.set_src(0, RES, 0, c0)
    u.tcall(0x0809EAEC, APP, 2, 0, 0)       # the Pads screen
    for _ in range(2):
        assert u.s.step()
    if pre:
        pre()
    u.msg(0x29, 0x00)                        # COPY pad (0, 0)
    u.msg(0x2A, 0x11)                        # PASTE on pad (1, 1)
    return c0


def src5():
    m = [c_ for a, c_, d, sl in u.mods(5) if d == RES and sl == 0]
    return m[0] if m else None


c0 = paste()
for _ in range(40):
    assert u.s.step()
c5 = src5()
k5 = (c5 or 0) & 0x3F
l5 = u.lane_get(k5) if c5 and (c5 & 0xE000) == 0x2000 and k5 < LANES else None
own5 = struct.unpack("<HHB", bytes(u.uc.mem_read(u.lane(k5) + 12, 4)) + bytes(u.uc.mem_read(u.lane(k5) + 10, 1)))
l0 = u.lane_get(0)
check("PASTE, 40 frames, no save: pad (1, 1)'s Res slot 0 names a lane of its own (another lane, bound to pad (1, 1) / Res / "
      "slot 0) with the copied take bit for bit; pad (0, 0) keeps its code, its lane and its take",
      l5 is not None and k5 != 0 and own5 == (0x105, RES, 0) and l5["bound"] == BOUND and take_of(l5) == tt and
      [c_ for a, c_, d, sl in u.mods(0) if d == RES and sl == 0] == [c0] and take_of(l0) == tt and l5["buf"] != l0["buf"],
      (hex(c5 or 0), own5, l5 and take_of(l5)[:4]))
check("... the copy's slot setup was sent again (stock's slot write, FUN_0809a5ac): the engine bound its lane to pad (1, 1) "
      "and attached it (the copy plays at once)", lle(k5)[:2] == (0x105, RES) and lle(k5)[3] in (1, 2) and att() >> k5 & 1,
      (lle(k5), hex(att())))
check("... the copy's engine side starts fresh on a lane an earlier take left (lle_fresh): no anchor (it plays from the "
      "take's own start, not a loop off), playback cursor 0, pass 0", fresh(k5) == (ANCHOR_NONE, 0, 0), fresh(k5))
u.s.call(u.e.sym["lr_clear"], c5, on="gui")
for _ in range(4):
    assert u.s.step()
check("Clear on the copy's code: the copy's take empties, the original keeps its take",
      u.lane_get(k5)["take"] == EMPTY and u.lane_get(0)["take"] == TAKE and take_of(u.lane_get(0)) == tt,
      (u.lane_get(k5)["take"], u.lane_get(0)["take"]))
ok_st, st_copy = u.s.call(u.e.sym["lr_ui_state"], c0, 0x105, RES, 0, on="gui")
check("the original's code asked for the copy's slot: no lane (the Take row and Clear of a copy never act on the original)",
      ok_st and st_copy & 0xFF == 5, st_copy)

c0 = paste()
for _ in range(40):
    assert u.s.step()
assert u.set_src(0, RES, 0, 6)              # pad (0, 0)'s Res slot 0: LREC -> lfo3 (what the Source list writes)
for _ in range(40):
    assert u.s.step()
v6 = src_vals(u.save())
check("PASTE, then the original's slot changed to lfo3, 40 frames, save: pad (1, 1) still writes the copied take",
      v6[5] == ref and v6[0] is None, ((v6[5] or "")[:24], (v6[0] or "")[:24]))


def steer():                                 # the upkeep's next lane: 0 (the original's); its next cell: 6 (the copy's
    u.w32(u.pool + 12, 0)                    # 5 is 15 frames away): the original changes before the copy is cloned
    u.w32(u.pool + 16, 6)


c0 = paste(steer)
pre_clone = src5()
assert u.set_src(0, RES, 0, 6)
for _ in range(2):
    assert u.s.step()
l0 = u.lane_get(0)
own0 = struct.unpack("<HH", bytes(u.uc.mem_read(u.lane(0) + 12, 4)))
check("PASTE, the original's slot changed before the copy got a lane of its own: the original's lane goes over to the copy "
      "(bound to pad (1, 1) / Res / slot 0, its take kept), the copy's setup sent again (the engine bound it there)",
      pre_clone == c0 and src5() == c0 and l0["bound"] == BOUND and own0 == (0x105, RES) and take_of(l0) == tt and
      lle(0)[:2] == (0x105, RES), (hex(pre_clone or 0), hex(src5() or 0), own0, l0["bound"], lle(0)))
for _ in range(30):
    assert u.s.step()
v7 = src_vals(u.save())
check("... and the save writes the take on pad (1, 1)", v7[5] == ref and v7[0] is None, ((v7[5] or "")[:24],))

# ---- the frames between a PASTE and the copy's own lane (2.6): the copy keeps the take as pasted. Steered as above,
# the copy's cell 15 frames away from a scan of one cell a frame
t2 = worst[5]
c0 = paste(steer)
u.s.call(u.e.sym["lr_clear"], c0, on="gui")  # Clear on the original right after the PASTE, before any GUI frame
for _ in range(20):
    assert u.s.step()
c5 = src5()
k5 = (c5 or 0) & 0x3F
check("PASTE, then Clear on the original before any GUI frame: the copy has a lane of its own with the take as pasted "
      "(a Clear first gives the copies their lanes), the original's take empties",
      c5 is not None and c5 != c0 and k5 < LANES and u.lane_get(k5)["take"] == TAKE and take_of(u.lane_get(k5)) == tt
      and u.lane_get(0)["take"] == EMPTY, (hex(c5 or 0), k5 < LANES and u.lane_get(k5)["take"], u.lane_get(0)["take"]))
c0 = paste(steer)
u.uc.mem_write(u.st + 8, b"\1")                 # REC pressed: a take armed (lr_state.phase, serial + 1, as phase_set
u.w32(u.st + 12, u.r32(u.st + 12) + 1)           # leaves them; the transport stopped, it stays armed)
for _ in range(2):
    assert u.s.step()
u.lane_put(0, t2, owner=0x100, target=RES, slot=0)   # 2 frames later the take is committed on the original ...
u.uc.mem_write(u.st + 8, b"\0")                 # ... and the phase back to idle, as commit() leaves it
u.w32(u.st + 12, u.r32(u.st + 12) + 1)
for _ in range(20):
    assert u.s.step()
c5 = src5()
k5 = (c5 or 0) & 0x3F
t2t = (t2[0], t2[1], t2[2], t2[3], list(t2[4]))
check("PASTE, REC pressed (a take armed), 2 GUI frames later a new take committed on the original: the copy keeps the "
      "take as pasted (while a take is armed or recording every cell is looked at every frame: its lane was its own from "
      "the first frame), the original plays the new one",
      c5 is not None and c5 != c0 and k5 < LANES and take_of(u.lane_get(k5)) == tt and take_of(u.lane_get(0)) == t2t,
      (hex(c5 or 0), k5 < LANES and take_of(u.lane_get(k5))[:4], take_of(u.lane_get(0))[:4]))


def arm_then_wait():                            # REC pressed before the PASTE, its serial change already seen by 3
    steer()                                     # GUI frames; then steered as above
    u.uc.mem_write(u.st + 8, b"\1")
    u.w32(u.st + 12, u.r32(u.st + 12) + 1)
    for _ in range(3):
        assert u.s.step()
    steer()


c0 = paste(arm_then_wait)
for _ in range(2):
    assert u.s.step()
u.lane_put(0, t2, owner=0x100, target=RES, slot=0)   # 2 frames after the PASTE the take is committed on the original
u.uc.mem_write(u.st + 8, b"\0")
u.w32(u.st + 12, u.r32(u.st + 12) + 1)
for _ in range(20):
    assert u.s.step()
c5 = src5()
k5 = (c5 or 0) & 0x3F
check("PASTE while a take is already armed (no new serial change after it), 2 GUI frames later a new take committed on "
      "the original: the copy keeps the take as pasted (every cell looked at every frame while armed), the original "
      "plays the new one",
      c5 is not None and c5 != c0 and k5 < LANES and take_of(u.lane_get(k5)) == tt and take_of(u.lane_get(0)) == t2t,
      (hex(c5 or 0), k5 < LANES and take_of(u.lane_get(k5))[:4], take_of(u.lane_get(0))[:4]))

# ================================================================ bank 2 erased
v = Unit(False)
srcs = [src_of(raw_of(*worst[0])), "lv", "lfo3"] + [None] * 13
v.load(project(v.booted, srcs))
r0 = [(a, c_) for a, c_, d, sl in v.mods(0) if d == RES]
r1 = [(a, c_) for a, c_, d, sl in v.mods(1) if d == RES]
r2 = [(a, c_) for a, c_, d, sl in v.mods(2) if d == RES]
check("no bank 2: src=\"lv<take>\" and src=\"lv\" load as none (the loader drops the slot, as any unknown name); "
      "lfo2 / lfo3 as stock", r0 == [(-300, 5)] and r1 == [(-300, 5)] and r2 == [(500, 6), (-300, 5)], (r0, r1, r2))
v.set_src(2, RES, 0, code(4, 9))
x4 = v.save().decode()
check("no bank 2: an LREC code saves with no src (stock's name table has none), the other slots as stock",
      '<modsource dest="res" slot="0" amount="500"/>' in x4 and 'src="lv' not in x4 and
      '<modsource dest="res" src="lfo2" slot="1" amount="-300"/>' in x4, re.findall(r'<modsource dest="res"[^>]*>', x4)[:4])

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
