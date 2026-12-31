"""The MOD page's SEQ rows (Seq / Glide) and the SEQ source in preset.xml (seqpage.c, bank 2; the stubs sx_src_name /
sx_src_code in src/name/rename_thunk.S, the loader sites and the two in-place matches in patches/savexml.py).

Run real, the whole firmware under Unicorn (fwrig.Sim), once with bank 2 live and once with it erased. A project loads
through the real loader with pad (0,0) a Sample pad whose "res" (0x11) slots are src="seq13g5" (Amount 500) and lfo2
(-300), and sequence (0,0) in mode 3 (dispmode="3", MOD) with 127 steps of values 1..127. The SEQ entry of the Source
table is the SEQ source's (code 0x4000); until that table has it, this run puts it in the last place (mod1's), as the
SEQ source's own build does with an entry of its own. The MOD mask (stepmod.h struct stepmod) is written as the sequencer side keeps it.
Checked, bank 2 live:
  - the loader reads "seq13g5" as 0x4000 | 5 << 5 | 13, every other source as stock; "seq0g0" / "seq16g20" too, and a
    name out of range or malformed ("seq17g0", "seq13", "seq1g21", "seqx") as stock does (no code);
  - the MOD page: the view's vtable is ours; a SEQ slot gets Seq (after Source) and Glide (only while Seq is not None):
    Seq lists None + only the MOD sequences (none MOD -> None; 13, 16 MOD -> None, 13, 16), refreshed on a mode change
    without any message; a sequence leaving MOD shows None, hides Glide, keeps the slot's number; it comes back with it;
  - turning Seq / Glide writes the slot's code (through stock's set message: refreshed, the row kept); Amount and Source
    rows act on their own slot (stock's row / 2 would hit the wrong one); picking SEQ again keeps Seq and Glide;
    Seq -> None writes seq 0 and hides Glide;
  - a page with no SEQ slot is stock's list, untouched;
  - the in-place matches (MOD page 0x080b797e, knob page 0x080b67b2): every code below 0x4000 as stock, 0x8000..0x87ff
    (MIDI CC) -> 0x8000 as stock, a SEQ code -> 0x4000;
  - save -> load -> save: src="seq<N>g<G>", dispmode="3", the 127 step values, the Amounts, byte-identical files and
    identical slots.
Bank 2 erased: the MOD view is stock's, the loader drops "seq13g5" (no code) and the writer drops a SEQ code's src as
the base does, a page is stock's six rows.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from unicorn.arm_const import UC_ARM_REG_R8, UC_ARM_REG_SP

import fwrig
from emu import RET, Emu

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
GUI_PTR, MODV, MOD_VT, TAG_REF, TAG_MSG = 0x24002E6C, 0x83F58, 0x080F0FEC, 0x080EAF38, 0x080CFBA4
J3_PTR, J3_STEPMOD = 0x56800 + 0x3E104, 0x40 + 0x8F0 + 0xC0 + 0x140 + 0x2E0 + 0x3200   # j3.h
P_MODSEQ, P_MODGLIDE, RES = 0x1F2, 0x1F3, 0x11
L_COUNT, L_ROW, L_SEL, ROW, ROW_ID, ROW_VAL = 0x9868, 0x986C, 0x9884, 0x328, 0x40C, 0xE8 + 0x70
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


def pack(n, g):
    return 0x4000 | g << 5 | n


def project(booted):
    x = booted.decode("utf-8")
    m = re.search(r'<cell row="0" column="0" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
    i = m.group(1)
    x = x.replace(m.group(0), f'<cell row="0" column="0" layer="0" filename="\\\\Kit\\\\s0.wav" type="sample">\n'
                              f'{i}<params {m.group(2)}/>\n{i}<modsource dest="res" src="seq13g5" slot="0" amount="500"/>\n'
                              f'{i}<modsource dest="res" src="lfo2" slot="1" amount="-300"/>\n')
    m = re.search(r'(<cell row="0" column="0" layer="1" seqsublayer="0" type="noteseq">\n *<params [^\n]*)dispmode="0"'
                  r'([^\n]*/>\n *)<sequence/>', x)
    ev = "".join(f'<seqevent step="{k}" type="note" strtks="{k * 960}" pitch="{k + 1}" lentks="960"/>' for k in range(127))
    return x.replace(m.group(0), f'{m.group(1)}dispmode="3"{m.group(2)}<sequence>{ev}</sequence>').encode("utf-8")


class Unit:
    def __init__(self, b2live):
        self.s = s = fwrig.Sim(fwrig.IMAGE, b2live, {"s0.wav": fwrig.wav16(96000, seed=1)})
        assert s.ok, s.b.crashes
        self.e, self.uc = s.e, s.uc
        ran, one, booted = s.save_project()
        assert ran and one
        s.settle(5)
        self.xml0 = project(booted)
        self.load(self.xml0)
        self.gui = self.e.r32(GUI_PTR) & 0xFFFFFFFF
        self.M, self.W = self.gui + MODV, self.gui + MODV + 0x5B0

    def load(self, xml):
        assert self.s.request_load(xml)[0]
        for k in range(60):
            assert self.s.step(gui=k % 3 == 0), self.s.b.crashes

    def save(self):
        """Save as the file command does: the live project into the disk object's block (FUN_08090704), then the writer"""
        self.s.call(0x08090704, self.e.r32(fwrig.DISK_OBJ + 0x2BC) & 0xFFFFFFFF, APP + 0x1840)
        return self.s.save_project()

    def tcall(self, fn, *args, count=60_000_000):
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

    def steps(self, n=4):
        for _ in range(n):
            assert self.s.step(), self.s.b.crashes

    def mods(self):
        cl = APP + 0x1840
        p, n = self.e.r32(cl + 0x10) & 0xFFFFFFFF, self.e.r16(cl + 0x14)
        return [struct.unpack("<iHHh", bytes(self.uc.mem_read(p + 12 * i, 10))) for i in range(n)]

    def slot(self, k):
        return next(((a, c) for a, c, d, sl in self.mods() if d == RES and sl == k), None)

    def j3(self):
        return self.e.r32((self.e.r32(0x38800F70) & 0xFFFFFFFF) + J3_PTR) & 0xFFFFFFFF

    def mask(self, *seqs):
        self.uc.mem_write(self.j3() + J3_STEPMOD, struct.pack("<I", sum(1 << (n - 1) for n in seqs)))
        self.steps(2)

    def vmsg(self, off, mid, c=0, d=0):
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", mid, 0, TAG_MSG, 0, 0, c, d, 0))
        vt = self.e.r32(self.M) & 0xFFFFFFFF
        r = self.tcall(self.e.r32(vt + off) & 0xFFFFFFFE, self.M, SCRATCH + 0x7C0)
        self.steps(4)
        return r

    def open(self):
        """MOD page on pad (0,0), target Res (as fxsend.c's frame sets one: stock's pad, the target, 0x66)"""
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, 0))
        self.tcall(0x0809EAEC, APP, 0x13, RES, 0)
        self.steps(4)
        self.uc.mem_write(self.M + 0x9E50, struct.pack("<H", RES))
        self.vmsg(0x34, 0x66)

    def rows(self):
        n = self.e.r32(self.W + L_COUNT)
        out = []
        for i in range(n):
            pid = self.e.r16(self.W + i * ROW + ROW_ID)
            out.append((pid, None if pid == 0x52 else self.e.r32(self.W + i * ROW + ROW_VAL)))   # list rows: the index
        return out

    def turn(self, row, value):
        """the list's row `row` set to `value`, as the list tells the view (0x3c: + 0xc value, + 0x10 the row's id)"""
        for o in (L_ROW, L_SEL):
            self.uc.mem_write(self.W + o, struct.pack("<I", row))
        self.vmsg(0x30, 0x3C, value, self.e.r16(self.W + row * ROW + ROW_ID))

    def names(self, pid):
        reg = self.e.r32(0x2401F4FC) & 0xFFFFFFFF
        _, typ, label, tab, n = struct.unpack("<HBxIII", bytes(self.uc.mem_read(reg + pid * 28, 16)))
        s = lambda a: bytes(self.uc.mem_read(a, 16)).split(b"\0")[0].decode()
        return typ, s(label) if label else "", [s(self.e.r32(tab + 4 * i) & 0xFFFFFFFF) for i in range(n)]


def seq_entry(u):
    """SEQ in the Source table (code 0x4000): the SEQ source's own entry, or (until the table has one) mod1's place"""
    tab = u.e.r32(0x080B7B00) & 0xFFFFFFFF
    codes = struct.unpack("<%dH" % u.e.r8(0x080B7994), bytes(u.uc.mem_read(tab, 2 * u.e.r8(0x080B7994))))
    if 0x4000 in codes:
        return codes.index(0x4000)
    k = len(codes) - 1
    u.uc.mem_write(tab + 2 * k, struct.pack("<H", 0x4000))
    u.uc.mem_write(SCRATCH + 0x900, b"SEQ\0")
    u.uc.mem_write((u.e.r32(0x080B6964) & 0xFFFFFFFF) + 4 * k, struct.pack("<I", SCRATCH + 0x900))
    return k


def code_of(u, name):
    u.uc.mem_write(SCRATCH + 0x940, name.encode() + b"\0")
    return u.s.call(u.e.sym["sx_src_code"], SCRATCH + 0x940)[1] & 0xFFFF


STOCK6 = [0x53, 0x52] * 3
ids = lambda rows: [i for i, _ in rows]

# ---- bank 2 live ----
u = Unit(True)
check("the loader: src=\"seq13g5\" -> 0x4000 | 5 << 5 | 13 on Res slot 0, Amount 500; lfo2 on slot 1 as stock",
      u.slot(0) == (500, pack(13, 5)) and u.slot(1) == (-300, 5), u.mods())
got = {n: code_of(u, n) for n in ("seq0g0", "seq16g20", "seq7g3", "seq17g0", "seq13", "seq1g21", "seqx", "lfo2")}
check("the loader's names: seq0g0 / seq16g20 / seq7g3 packed; seq17g0, seq13, seq1g21, seqx none (as stock); lfo2 stock's",
      got == {"seq0g0": 0x4000, "seq16g20": pack(16, 20), "seq7g3": pack(7, 3), "seq17g0": 0, "seq13": 0, "seq1g21": 0,
              "seqx": 0, "lfo2": 5}, {k: hex(v) for k, v in got.items()})
K = seq_entry(u)
u.mask()
u.open()
vt = u.e.r32(u.M) & 0xFFFFFFFF
check("the MOD view's vtable is ours (bank 2), stock's otherwise", vt >= 0x08100000 and vt != MOD_VT, hex(vt))
check("Seq / Glide are registry lists: 'Seq:' None (no sequence in MOD), 'Glide:' 0.00 s .. 1.00 s in 0.05 s",
      u.names(P_MODSEQ) == (5, "Seq:", ["None"]) and
      u.names(P_MODGLIDE) == (5, "Glide:", ["%.2f s" % (k * 0.05) for k in range(21)]), (u.names(P_MODSEQ), u.names(P_MODGLIDE)))
check("no sequence in MOD: slot 0 shows Source SEQ, Seq None, no Glide, its Amount; slots 1 / 2 as stock",
      u.rows() == [(0x53, K), (P_MODSEQ, 0), (0x52, None), (0x53, 4), (0x52, None), (0x53, 0), (0x52, None)], u.rows())
u.mask(13, 16)
check("13 and 16 in MOD: Seq None, 13, 16, the page rebuilt at once (no message): Seq 13, Glide 0.25 s",
      u.names(P_MODSEQ)[2] == ["None", "13", "16"] and ids(u.rows()) == [0x53, P_MODSEQ, P_MODGLIDE] + STOCK6[1:] and
      u.rows()[1:3] == [(P_MODSEQ, 1), (P_MODGLIDE, 5)], (u.names(P_MODSEQ), u.rows()))
u.mask(16)
check("13 leaves MOD: Seq None, Glide hidden, the slot keeps 13 (code untouched)",
      u.names(P_MODSEQ)[2] == ["None", "16"] and u.rows()[:3] == [(0x53, K), (P_MODSEQ, 0), (0x52, None)] and
      u.slot(0) == (500, pack(13, 5)), (u.rows(), u.slot(0)))
u.mask(13, 16)
check("13 back in MOD: the link returns (Seq 13, Glide 0.25 s)", u.rows()[1:3] == [(P_MODSEQ, 1), (P_MODGLIDE, 5)], u.rows())
u.turn(1, 2)
check("Seq -> 16: the slot's code 0x4000 | 5 << 5 | 16, Amount kept, the page refreshed, the row kept",
      u.slot(0) == (500, pack(16, 5)) and u.rows()[1] == (P_MODSEQ, 2) and u.e.r32(u.W + L_ROW) == 1, (u.slot(0), u.rows()))
u.turn(2, 10)
check("Glide -> 0.50 s: 0x4000 | 10 << 5 | 16, the row kept",
      u.slot(0) == (500, pack(16, 10)) and u.rows()[2] == (P_MODSEQ + 1, 10) and u.e.r32(u.W + L_ROW) == 2, (u.slot(0), u.rows()))
u.turn(3, 700)
check("Amount (row 3, not stock's row 3 = slot 1's Amount): slot 0 -> 700, slot 1 untouched",
      u.slot(0) == (700, pack(16, 10)) and u.slot(1) == (-300, 5), u.mods())
u.turn(4, 5)
check("Source of slot 1 (row 4): LFO3 on slot 1, slot 0 untouched", u.slot(1) == (-300, 6) and u.slot(0) == (700, pack(16, 10)),
      u.mods())
u.turn(0, K)
check("SEQ picked again on slot 0: Seq 16 and Glide 0.50 s kept", u.slot(0) == (700, pack(16, 10)), u.mods())
u.turn(1, 0)
check("Seq -> None: seq 0 written (Glide kept in the code), Glide hidden",
      u.slot(0) == (700, pack(0, 10)) and ids(u.rows())[:3] == [0x53, P_MODSEQ, 0x52], (u.slot(0), u.rows()))
u.turn(1, 1)
u.turn(0, 4)
check("slot 0 to LFO2: the page is stock's six rows again (no SEQ slot), the list untouched by ours",
      u.slot(0) == (700, 5) and u.rows() == [(0x53, 4), (0x52, None), (0x53, 5), (0x52, None), (0x53, 0), (0x52, None)], u.rows())
u.turn(0, K)
u.turn(1, 2)
u.turn(2, 10)
check("SEQ from LFO2: bare SEQ (None), then Seq 16, Glide 0.50 s", u.slot(0) == (700, pack(16, 10)), u.mods())

# the two in-place matches, run on their own: r8 (MOD page) / r0 (knob page) in, out
img = Emu(fwrig.IMAGE, "out/cave.elf")
stock = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
for at, reg, name in ((0x080B797E, UC_ARM_REG_R8, "MOD page"), (0x080B67B2, UC_ARM_REG_R0, "knob page")):
    def run(c, at=at, reg=reg):
        img.uc.reg_write(reg, c)
        img.uc.emu_start(at | 1, at + 10)
        return img.uc.reg_read(reg)
    codes = list(range(0, 0x40)) + [0x8000 | ch << 7 | cc for ch in range(16) for cc in (0, 1, 74, 119, 127)]
    seqs = [pack(n, g) for n in range(17) for g in range(21)]
    check(f"{name} match: codes below 0x4000 and MIDI CC as stock (CC -> 0x8000), SEQ codes -> 0x4000",
          all(run(c) == c for c in codes[:0x40]) and all(run(c) == 0x8000 for c in codes[0x40:]) and
          all(run(c) == 0x4000 for c in seqs) and stock[at - 0x08040000:at - 0x08040000 + 10] != img.uc.mem_read(at, 10))

# save -> load -> save
ran, one, x1 = u.save()
t = x1.decode()
seq = re.search(r'<cell row="0" column="0" layer="1" seqsublayer="0" type="noteseq">.*?</cell>', t, re.S).group(0)
check("saved: src=\"seq16g10\" Amount 700 on Res slot 0, lfo3 -300 slot 1",
      ran and one and '<modsource dest="res" src="seq16g10" slot="0" amount="700"/>' in t and
      '<modsource dest="res" src="lfo3" slot="1" amount="-300"/>' in t, re.findall(r'<modsource dest="res"[^>]*>', t))
check("saved: the MOD sequence's dispmode=\"3\" and its 127 step values 1..127",
      'dispmode="3"' in seq and [int(p) for p in re.findall(r'pitch="(\d+)"', seq)] == list(range(1, 128)), seq[:300])
before = u.mods()
u.load(x1)
_, _, x2 = u.save()
check("load -> save again: the same slots (codes, Amounts) and a byte-identical preset.xml",
      u.mods() == before and x2 == x1, (u.mods(), before, len(x1), len(x2)))

# ---- bank 2 erased ----
v = Unit(False)
check("no bank 2: the loader drops the src=\"seq13g5\" slot (stock: an unknown name), lfo2 as stock",
      v.slot(0) is None and v.slot(1) == (-300, 5), v.mods())
seq_entry(v)
cl = APP + 0x1840
p = v.e.r32(cl + 0x10) & 0xFFFFFFFF
v.uc.mem_write(p + 4, struct.pack("<H", pack(13, 5)))
ran, one, x3 = v.save()
check("no bank 2: a SEQ code's src is dropped as the base writer does (stock's name table has none)",
      ran and one and '<modsource dest="res" slot="1" amount="-300"/>' in x3.decode(), re.findall(r'<modsource dest="res"[^>]*>', x3.decode()))
v.open()
check("no bank 2: the MOD view is stock's (vtable 0x080f0fec), six rows", v.e.r32(v.M) & 0xFFFFFFFF == MOD_VT and
      ids(v.rows()) == STOCK6, (hex(v.e.r32(v.M) & 0xFFFFFFFF), v.rows()))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
