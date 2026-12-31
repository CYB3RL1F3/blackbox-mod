"""LIVE REC's screens (liverec_ui.c, seqpage.c, ccvis.c; liverec.h): the Source row "LIVE REC", the Take row,
the pad view's slot boxes, the played value on the knob.

Real firmware runs (fwrig.Sim: boot, the GUI / disk / audio tasks; test_seqpage.py's Unit: pad (0,0) a Sample pad with
Res slot 0 SEQ (seq13g5, Amount 500), slot 1 LFO2 (-300), slot 2 empty; the DMA2D's fills at register level as
test_ccvis.py runs them). The engine's side is reached only through liverec.h: with the engine's stub in the tree,
lr_pick is answered here with LR_CODE(3, 5); with the real engine, its own lr_pick runs and the code it writes must name
a lane. lr_ui_state (asked by the screens' files only) and lr_lane_of (asked by ccvis.c only) are answered here so every
state can be shown. Checked:
  - ids: the Take rows' three registry ids (seqpage.c P_TAKE_IDS) are free: no stock registration
    (research/stock_param_ids.txt), none of ours (the registration hooks run as test_param_ids.py runs them), no other
    0x1xx literal in src/, not the Gate's 0x1c2..0x1c6, and their registry entries are empty after boot;
  - bank 2 live, the MOD page of pad (0,0) Res: list 0x53 holds 23 names, bank 1's 17 with "LIVE REC" at row 7 (LR_ROW,
    after MOD SEQ; 2.7), SCRIPT after it (2.13) and MAC1 .. MAC4 after them all (2.12), 23 rows selectable; the FX 1-4 sends' pages (targets 0xd9 / 0xda / 0x14e / 0x14f) the same; a
    sequence's MOD page 17;
  - the pick of row 7 on slot 2 (our list, the SEQ slot shows it; 2.7): the slot's code LR_CODE_PEND0 (its Amount was
    0: now 1000, as 2.6's pick), its lane reserved (LR_SOFT, none in use), no lr_pick; at the next REC press (playing,
    + 0x143 rising; then REC again, the hand still: no take) the reserved lane bound and the slot given its code, Amount
    1000, the project marked changed, the page rebuilt with Source "LIVE REC" (row 7) and the Take row;
    the Take row's names: "Take:", the state, "Clear", for each of the six states (and the row rebuilt when it changes);
    LREC picked again keeps the slot (no second lr_pick); "Clear" calls lr_clear(code) and shows the state again; another
    Source (LFO2) through stock: code 5, the Take row gone; on stock's own list (no SEQ / LREC slot) a pick of row 7 is
    caught all the same (LR_CODE_PEND0, its lane bound at the next REC press); slot 2 then to LFO2: its Amount back to 0
    (the LIVE REC pick set it from 0, no take since);
  - R5: stock's index -> code table (bank 1, 17 entries, literal 0x0809a69c) is never read at index 17 (a read watch on
    its 18th entry, and stock's indexing at 0x0809a606 never runs with an index above 16), the whole run;
  - the pad view (screen 0x18): an LREC slot's box with its take armed: the box's four edges red (palette 6), its inside
    stock's; recording: the box red; every other pixel stock's; the clipped draw (a knob redraw) draws the mark too; back
    to EMPTY: the box's vtable stock's again, the frame byte for byte the frame with no mark. The partial passes these two
    compare are drawn with ccvis.c's grey needles off (Res has MOD SEQ and LFO 2: its grey needle moves from frame to
    frame, test_knobvis.py holds it), and the same passes with them on may differ by grey pixels (22) in Res's knob only;
  - the played value (2.7: on a big knob a LIVE REC take is the grey needle's, from the engine's own sum: see
    test_knobvis.py): lane playing at 0.25 on Res (setting 50.0 %, Amount 100 %) with no take the engine plays: the
    label stays the setting's "50.0%" in white, no cyan "75.0%", and the grey needle's sums (ccvis.c's, stock's
    FUN_0806fb30) never read the lane; the same lane another pad's (a pasted copy's code): stock's "50.0%"; not
    playing: stock's "50.0%" in white;
  - the Source rows' own count (stock's list widget keeps the registry's count from when it built the row): the MOD page
    opened as INFO opens it (set_screen only), first visit, a sequence's page after a pad's, a pad's after a sequence's;
  - pixels with no LREC slot: Pads, Main, LFO, Conf, MOD page, Mixer, sequence and FX knob screens, both passes, equal to
    the image with liverec_ui.c's entries stubbed (lrui_frame, lrui_src_list, lrui_src_names);
  - CPU: liverec_ui.c's instructions per GUI frame with no lane in use (another screen, pad view, MOD page) and with an
    armed lane on the pad view, held to small ceilings (sqp_frame calls into it only while a lane is in use or a box is
    marked);
  - bank 2 erased: list 0x53 is bank 1's 17 names, the Take ids' registry entries empty, the MOD view's vtable stock's,
    an LREC code's box keeps stock's vtable (cyan, as any used slot).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct
import time

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2

t0 = time.time()
_src = open("tests/seqs/test_seqpage.py").read()
exec(compile(_src[:_src.index("# ---- bank 2 live ----")], "test_seqpage_head", "exec"))   # Unit, APP, SCRATCH, ...

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


W, H = 320, 240
DMA2D, RAM = 0x52001000, 0x74000000
SURF, DC, BUF, FAKE = RAM, RAM + 0x100, RAM + 0x1000, RAM + 0x30000
LR_ROW, R_SRC, RES = 7, 0x53, 0x11                  # LIVE REC's row: after MOD SEQ (2.7)
N_B1 = 17                                            # stock's index -> code table (bank 1): 17 entries
CODES_LIT, CODES_IDX = 0x0809A69C, 0x0809A606
VT_BOX, PV_BOX0, PV_BOX_G, PV_BOX_K, PV_BIG0 = 0x080EFDC8, 0xD09C, 0xDC, 0x38, 0xA5E8 + 0x40
STATES = ["Empty", "Armed", "Rec", "1 loop", "2 loops", "No lane"]
_m = re.search(r"#define P_TAKE_IDS ([^\n]*)", open("src/seqs/seqpage.c").read())
TAKE_IDS = [int(x, 16) for x in _m.group(1).replace("u", "").split(",")] if _m else []
LR_CODE = lambda lane, gen: 0x2000 | (gen & 0x7F) << 6 | (lane & 0x3F)   # noqa: E731
LR_PEND = LR_CODE(0x3F, 1)                           # liverec.h LR_CODE_PEND: picked, its lane bound at the REC press
LR_PEND0 = LR_CODE(0x3F, 2)                          # ... LR_CODE_PEND0: the same, its Amount set from 0 by the pick


def j3_lrec():
    """J3_LREC from j3.h (its chain of #defines, evaluated)"""
    txt = open("src/core/j3.h").read()
    defs = dict(re.findall(r"#define (J3_\w+) +(\([^\n/]*\)|0x[0-9a-fA-F]+u?|\d+u?)", txt))
    def ev(name):
        e = defs[name]
        e = re.sub(r"(0x[0-9a-fA-F]+|\d+)u\b", r"\1", e)
        return eval(re.sub(r"J3_\w+", lambda m: str(ev(m.group(0))), e))
    return ev("J3_LREC")


J3_LREC = j3_lrec()


def text_ranges(names):
    mp = open("out/cave.map").read()
    out = []
    for n in names:
        m = re.search(r"\.text\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+) out/obj/%s\.o" % n, mp)
        out.append((int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2), 16)))
    return out


class LU(Unit):
    """test_seqpage.py's Unit, with the DMA2D's fills (test_ccvis.py's), a draw, and the engine's answers"""

    def __init__(self, b2live, clean=False):
        super().__init__(b2live)
        e, uc = self.e, self.uc
        self.calls = {"pick": [], "clear": []}
        self.box = {"state": None, "lane": None}
        if clean:
            for n in ("lrui_frame", "lrui_src_list", "lrui_src_names"):
                e.stub(e.sym[n], value=0)
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 3)
        uc.mem_map(RAM, 0x40000)
        self.real = b2live and (self.s.call(e.sym["lr_state"])[1] & 0xFFFFFFFF) != 0
        if not b2live:
            return
        (ui_lo, ui_hi), (sp_lo, sp_hi), (cc_lo, cc_hi) = text_ranges(["liverec_ui", "seqpage", "ccvis"])
        self.ui_range = (ui_lo, ui_hi)

        def ret(v):
            uc.reg_write(UC_ARM_REG_R0, v & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        def ui_state(uc_, a, sz, _):
            lr = uc_.reg_read(UC_ARM_REG_LR)
            if self.box["state"] is not None and (ui_lo <= lr < ui_hi or sp_lo <= lr < sp_hi):
                ret(self.box["state"])

        def lane_of(uc_, a, sz, _):
            lr = uc_.reg_read(UC_ARM_REG_LR)
            if self.box["lane"] is not None and cc_lo <= lr < cc_hi:
                ret(self.box["lane"])

        def pick(uc_, a, sz, _):
            args = tuple(uc_.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
            self.calls["pick"].append(args)
            if not self.real:
                ret(LR_CODE(3, 5))

        def clear(uc_, a, sz, _):
            self.calls["clear"].append(uc_.reg_read(UC_ARM_REG_R0))
        uc.hook_add(UC_HOOK_CODE, ui_state, begin=e.sym["lr_ui_state"], end=e.sym["lr_ui_state"])
        uc.hook_add(UC_HOOK_CODE, lane_of, begin=e.sym["lr_lane_of"], end=e.sym["lr_lane_of"])
        uc.hook_add(UC_HOOK_CODE, pick, begin=e.sym["lr_pick"], end=e.sym["lr_pick"])
        uc.hook_add(UC_HOOK_CODE, clear, begin=e.sym["lr_clear"], end=e.sym["lr_clear"])

    def _dma2d_cr(self, uc, access, addr, size, value, _):
        cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
        if cr & 1:
            uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    def _dma2d(self, uc, access, addr, size, value, _):
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]  # noqa: E731
        if (value >> 16) & 7 != 3:
            uc.mem_write(DMA2D + 4, struct.pack("<I", 2))
            return
        nlr, omar, oor, opf, col = r(0x44), r(0x3C), r(0x40) & 0xFFFF, r(0x34) & 7, r(0x38)
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(opf, 1)
        for y in range(nl):
            uc.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def draw(self, full, partial):
        uc = self.uc
        uc.mem_write(SURF, struct.pack("<IHHBBH", BUF, W, H, 5, 1, 1))
        uc.mem_write(BUF, bytes(W * H))
        uc.mem_write(DC, struct.pack("<BBHII", full, partial, 0, SURF, 0))
        ok, _ = self.s.call(0x080AB5B8, self.gui + 0x280, DC)
        assert ok, self.s.b.crashes
        return bytes(uc.mem_read(BUF, W * H))

    def passes(self):
        return self.draw(1, 0), self.draw(0, 1)

    def screen(self, n, ref=0, target=0, frames=4):
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, ref))
        self.uc.mem_write(APP + 0x28, struct.pack("<H", ref))
        self.tcall(0x0809EAEC, APP, n, target, 0)
        self.steps(frames)

    def open_on(self, ref, target):
        """the MOD page on ref's target (as test_seqpage.py's open)"""
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, ref))
        self.tcall(0x0809EAEC, APP, 0x13, target, 0)
        self.steps(4)
        self.uc.mem_write(self.M + 0x9E50, struct.pack("<H", target))
        self.uc.mem_write(self.M + 0x9E4C, struct.pack("<H", ref))
        self.vmsg(0x34, 0x66)

    def reg(self, pid):
        r = self.e.r32(0x2401F4FC) & 0xFFFFFFFF
        return struct.unpack("<7I", bytes(self.uc.mem_read(r + pid * 28, 28)))

    def lrstate(self):
        return self.j3() + J3_LREC

    def labels_drawn(self, full, partial):
        out = []

        def hook(uc, a, sz, _):
            lab = uc.reg_read(UC_ARM_REG_R0)
            out.append((bytes(uc.mem_read(lab + 0x31, 0x20)).split(b"\0")[0].decode("latin-1"), uc.mem_read(lab + 0x53, 1)[0]))
        hs = [self.uc.hook_add(UC_HOOK_CODE, hook, begin=a, end=a) for a in (0x080C3D2C, 0x080C3FC6)]
        self.draw(full, partial)
        for h in hs:
            self.uc.hook_del(h)
        return out

    def count_in(self, lo, hi):
        n = [0]
        h = self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: n.__setitem__(0, n[0] + 1), begin=lo, end=hi - 1)
        self.steps(1)
        self.uc.hook_del(h)
        return n[0]


def str_at(u, a):
    return bytes(u.uc.mem_read(a, 16)).split(b"\0")[0].decode("latin-1")


def names_of(u, pid):
    e = u.reg(pid)
    return [str_at(u, u.e.r32(e[2] + 4 * i) & 0xFFFFFFFF) for i in range(e[3])] if e[2] else []


# ---------------------------------------------------------------- the Take ids
src_txt = open("src/seqs/seqpage.c").read()
stock_ids = {int(x, 16) for x in open("research/stock_param_ids.txt").read().splitlines() if x and not x.startswith("#")}
_pid = open("tests/whole/test_param_ids.py").read()
_g = {"__name__": "pid", "__file__": __file__}
exec(compile(_pid[:_pid.index("ours = [")], "test_param_ids_head", "exec"), _g)
ours_ids = {i for ids in _g["per"].values() for i in ids}
lits = {}
for f in paths.sources():
    for x in re.findall(r"\b0x(1[0-9a-fA-F]{2})u?\b", open(f).read()):
        lits.setdefault(int(x, 16), set()).add(f)
check("seqpage.c names the Take rows' three registry ids (P_TAKE_IDS)", len(TAKE_IDS) == 3, TAKE_IDS)
TAKE_IDS = TAKE_IDS or [0x102, 0x103, 0x105]
check(f"the Take rows' registry ids {[hex(i) for i in TAKE_IDS]}: 3 distinct, below 0x1f4, no stock registration, none of "
      "ours, not the Gate's 0x1c2..0x1c6, no other 0x1xx literal in src/ but seqpage.c's",
      len(set(TAKE_IDS)) == 3 and all(i < 0x1F4 and i not in stock_ids and i not in ours_ids and not 0x1C2 <= i <= 0x1C6
                                      and lits.get(i, set()) <= {"src/seqs/seqpage.c"} for i in TAKE_IDS),
      [(hex(i), i in stock_ids, i in ours_ids, lits.get(i)) for i in TAKE_IDS])

# ---------------------------------------------------------------- bank 2 live
u = LU(True)
e, uc = u.e, u.uc
print(f"     engine: {'real' if u.real else 'stub'} (lr_state {'!= 0' if u.real else '== 0'})")
check("after boot the Take ids' registry entries are empty", all(u.reg(i) == (0,) * 7 for i in TAKE_IDS),
      [u.reg(i) for i in TAKE_IDS])
codes_tab = e.r32(CODES_LIT) & 0xFFFFFFFF
bank1_names = names_of(u, R_SRC)
watch = {"reads": [], "idx": []}
uc.hook_add(UC_HOOK_MEM_READ, lambda uc_, acc, a, sz, v, _: watch["reads"].append((hex(a), hex(uc_.reg_read(UC_ARM_REG_PC)))),
            begin=codes_tab + 2 * N_B1, end=codes_tab + 2 * N_B1 + 1)
uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: watch["idx"].append(uc_.reg_read(UC_ARM_REG_R2)), begin=CODES_IDX, end=CODES_IDX)
check("bank 1's list 0x53 after boot: 17 names, none 'LIVE REC'", len(bank1_names) == 17 and "LIVE REC" not in bank1_names, bank1_names)


# the Source rows' own count: stock's list widget copies the registry's count when it builds a row (0x080b10ea ->
# 0x080b0998: widget + 0x154; its value setter 0x080b0904 clamps to it), so it must be right when stock builds the rows.
# The MOD page opened as stock's INFO opens it: set_screen(0x13) only, no refresh of ours after it
def src_widgets():
    n = e.r32(u.W + L_COUNT)
    return [e.r32(u.W + 0xE8 + r * ROW + 0x38 + 0x154) for r in range(min(n, 12))
            if e.r16(u.W + 0xE8 + r * ROW + 0x324) == R_SRC]


def info_open(ref, tgt):
    u.tcall(0x0809EAEC, APP, 2, 0, 0)
    u.steps(3)
    uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, ref))
    u.tcall(0x0809EAEC, APP, 0x13, 0, 0)
    uc.mem_write(u.M + 0x9E50, struct.pack("<H", tgt))
    u.steps(6)
    return src_widgets()


CUT = 0xC8                                           # dualfilcutoff: no mod slot on pad (0,0) in this project
w1 = info_open(0, CUT)
check(f"first MOD page since boot, opened as INFO opens it, pad (0,0) Cutoff (no slot there): every Source row's list "
      f"widget counts 23 (LREC, SCRIPT, the macros selectable) {w1}", len(w1) == 3 and set(w1) == {23}, w1)
w2 = info_open(0x100, 0x86)
check(f"then a sequence's MOD page (ref 0x100, Step Count), opened the same way: every Source row counts 17 {w2}",
      len(w2) == 3 and set(w2) == {17}, w2)
w3 = info_open(0, CUT)
check(f"then pad (0,0) Cutoff again: 23 {w3}", len(w3) == 3 and set(w3) == {23}, w3)
w4 = info_open(0, RES)
check(f"pad (0,0) Res (a SEQ slot there: our list): 23 {w4}", len(w4) == 3 and set(w4) == {23}, w4)

u.open()
names23 = names_of(u, R_SRC)
check("MOD page of pad (0,0) Res: list 0x53 holds 23 names, bank 1's 17 with 'LIVE REC' at row 7 and SCRIPT at 8, then MAC1 .. MAC4 (count 23: row 22 "
      "selectable)", names23 == bank1_names[:LR_ROW] + ["LIVE REC", "SCRIPT"] + bank1_names[LR_ROW:] + ["MAC1", "MAC2", "MAC3", "MAC4"] and
      u.reg(R_SRC)[3] == 23, names23)
rows0 = u.rows()
check("the page as before: slot 0 SEQ (Seq row), slot 1 LFO2, slot 2 none", ids(rows0) == [0x53, P_MODSEQ, 0x52, 0x53, 0x52, 0x53, 0x52],
      rows0)
u.uc.mem_write(APP + 0x8CC4, b"\0")
u.turn(5, LR_ROW)                                    # slot 2's Source row -> LIVE REC
picked = u.slot(2) or (0, 0)
soft0 = (e.r32(u.lrstate() + 24 + 16) & 0xFFFFFFFF, e.r32(u.lrstate() + 4) & 0xFFFFFFFF) if u.real else (1, 0)
check("row 7 picked on slot 2 (2.7): the slot's code LR_CODE_PEND0, Amount 1000 (it was 0, as 2.6's pick), its lane "
      "reserved (lre.soft), none in use, no lr_pick", picked == (1000, LR_PEND0) and not u.calls["pick"] and
      soft0[0] != 0 and soft0[1] == 0, (picked, u.calls["pick"], soft0))
changed0, rows_p = e.r8(APP + 0x8CC4), u.rows()
check("... at once, before any REC press: the project marked changed (stock's set message ran: app + 0x8cc4), the page "
      "rebuilt: slot 2's Source shows LIVE REC (row 7), then its Take row, then its Amount",
      changed0 == 1 and rows_p[5:] == [(0x53, LR_ROW), (TAKE_IDS[2], 0), (0x52, None)], (changed0, rows_p))
ENG = e.r32(0x2400A9C0 + 0x9A74) & 0xFFFFFFFF        # the engine (lr_tick's)


def arm():
    """REC pressed while playing (+0x143 rising, as stock's REC press), then REC again (the hand still: no take)"""
    uc.mem_write(ENG + 0x38, b"\1")
    uc.mem_write(ENG + 0x143, b"\0")
    u.steps(2)
    uc.mem_write(ENG + 0x143, b"\1")
    u.steps(2)
    uc.mem_write(ENG + 0x143, b"\0")
    u.steps(2)


arm()                                                # 2.7: the REC press binds the reserved lane, the frame its code
code = u.slot(2) or (0, 0)
rows1 = u.rows()
if u.real:
    lane_ok = (code[1] & 0xE000) == 0x2000 and (code[1] & 0x3F) < 16 and \
        (u.s.call(e.sym["lr_lane_of"], code[1])[1] & 0xFFFFFFFF) != 0
else:
    lane_ok = code[1] == LR_CODE(3, 5)
check("row 7 picked on slot 2, then REC pressed: the reserved lane bound, the slot given its code (an LREC code naming "
      "a lane), Amount 1000, no lr_pick", u.calls["pick"] == [] and lane_ok and code[0] == 1000, (u.calls["pick"], code))
check("... the project marked changed (stock's set message ran: app + 0x8cc4)", e.r8(APP + 0x8CC4) == 1)
check("... the page rebuilt: slot 2's Source shows LIVE REC (row 7), then its Take row, then its Amount",
      rows1[5:] == [(0x53, LR_ROW), (TAKE_IDS[2], 0), (0x52, None)], rows1)
for st, txt in enumerate(STATES):
    u.box["state"] = st
    u.steps(2)
    nm = names_of(u, TAKE_IDS[2])
    lab = str_at(u, u.reg(TAKE_IDS[2])[1])
    check(f"state {st}: the Take row reads 'Take:' {txt!r}, then 'Clear' (rebuilt: the row's value 0)",
          lab == "Take:" and nm == [txt, "Clear"] and u.rows()[6] == (TAKE_IDS[2], 0), (lab, nm, u.rows()))
u.box["state"] = 3
u.steps(2)
u.turn(5, LR_ROW)
check("LREC picked again on the LREC slot: kept (no lr_pick, same code, same Amount)",
      len(u.calls["pick"]) == 0 and u.slot(2) == code, (u.calls["pick"], u.slot(2)))
u.turn(6, 1)
check("'Clear' on the Take row: lr_clear(the slot's code) once, the row back to the state (value 0), the slot kept",
      u.calls["clear"] == [code[1]] and u.rows()[6] == (TAKE_IDS[2], 0) and u.slot(2) == code, (u.calls["clear"], u.rows()))
u.turn(6, 0)
check("the Take row turned to the state itself: nothing cleared", len(u.calls["clear"]) == 1, u.calls["clear"])

# the pad view's boxes
u.box["state"] = 0
u.screen(0x18)
v = e.r32(u.gui + 0x2B4) & 0xFFFFFFFF
g_res = next(g for g in range(8) if e.r16(v + PV_BIG0 + g * 0x3D0 + 0x94) == RES)
box = v + PV_BOX0 + g_res * PV_BOX_G + (2 - 2) * PV_BOX_K   # slot s's box: 2 - s (FUN_080a4ff6 hands the codes reversed)
bx, by, bw, bh = struct.unpack("<4i", bytes(uc.mem_read(box + 4, 16)))
if not u.real:
    uc.mem_write(u.lrstate() + 4, struct.pack("<I", 1 << 3))   # lr_state.used: lane 3 (the stub engine keeps none)
plain = u.passes()
CCV_GREY = (u.s.call(e.sym["j3_block_b2"])[1] & 0xFFFFFFFF) + 0x20 + 16   # ccvis.c's state (J3_CCVIS): which knobs are grey


def ungrey():
    """the partial pass with ccvis.c's grey needles off"""
    k = bytes(uc.mem_read(CCV_GREY, 1))
    uc.mem_write(CCV_GREY, b"\0")
    fb = u.draw(0, 1)
    uc.mem_write(CCV_GREY, k)
    return fb


plain0 = ungrey()
vt_plain = e.r32(box) & 0xFFFFFFFF


def at(x, y):
    """a rectangle's pixel (x, y: y counts upward) in the frame buffer"""
    return (H - 1 - y) * W + x


def box_px(fb):
    return [fb[at(bx + x, by + y)] for y in range(bh) for x in range(bw)]


def diff_px(a, b):
    return {i for i in range(W * H) if a[i] != b[i]}


kr = v + PV_BIG0 + g_res * 0x3D0                      # Res's knob: where its grey needle may be
kx, ky, kw, kh = struct.unpack("<4i", bytes(uc.mem_read(kr + 4, 16)))
kcx, kcy = kx + kw // 2, ky + kh // 2 + (0 if e.r8(kr + 0x3C9) else 4)   # its needle's centre (FUN_080a9900)
in_knob = {at(kcx + x, kcy + y) for y in range(-16, 17) for x in range(-16, 17) if x * x + y * y <= 16 * 16}   # its disc


def same_partial(fb, fb0):
    """a partial pass is the unmarked one: byte for byte with the grey needles off (fb0); as drawn (fb), it differs from
    that by grey pixels in Res's knob only: on its needle's disc (16 px round its centre), never in a slot's box"""
    d_ = diff_px(fb, fb0)
    return fb0 == plain0 and d_ <= in_knob and all(fb[i] == 22 for i in d_)


inside = {at(bx + x, by + y) for y in range(bh) for x in range(bw)}
edges = {at(bx + x, by + y) for y in range(bh) for x in range(bw) if x in (0, bw - 1) or y in (0, bh - 1)}
check(f"pad view, the take empty: Res's slot 2 box (the bottom one) ({bx},{by} {bw}x{bh}) stock's vtable, cyan (10) as any used slot",
      vt_plain == VT_BOX and set(box_px(plain[0])) == {10}, (hex(vt_plain), set(box_px(plain[0]))))
drawn = []
hb = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: uc_.reg_read(UC_ARM_REG_R0) == box and
                 drawn.append((a, uc_.mem_read(uc_.reg_read(UC_ARM_REG_R1), 1)[0])), begin=0x080A373A, end=0x080A373A)
u.box["state"] = 1
u.steps(2)
check("armed: the GUI's own frames redraw the box (stock's box draw, called through the mark's draw, on the full pass)",
      any(f for _, f in drawn), drawn)
uc.hook_del(hb)
armed = u.passes()
d = diff_px(plain[0], armed[0])
check("armed: the box's vtable ours, its four edges red (6), its inside cyan, no other pixel changed (both passes)",
      e.r32(box) & 0xFFFFFFFF != VT_BOX and d == edges and all(armed[0][i] == 6 for i in edges) and armed[1] == plain[1],
      (len(d), len(edges), sorted(set(armed[0][i] for i in d))))
u.box["state"] = 2
u.steps(2)
rec, rec0 = u.passes(), ungrey()
d = diff_px(plain[0], rec[0])
check("recording: the box red, nothing else", d == inside and all(rec[0][i] == 6 for i in inside) and
      same_partial(rec[1], rec0), (len(d), len(inside), len(diff_px(rec0, plain0))))
uc.mem_write(BUF, bytes(W * H))
uc.mem_write(DC, struct.pack("<BBHII", 1, 0, 0, SURF, 0))
uc.mem_write(SCRATCH + 0x980, struct.pack("<4i", bx - 20, by - 5, 60, 30))
u.s.call(e.r32((e.r32(box) & 0xFFFFFFFF) + 8) & 0xFFFFFFFF, box, DC, SCRATCH + 0x980)
clip = bytes(uc.mem_read(BUF, W * H))
check("recording, the box's clipped draw (a redraw of the knob's area): red too", all(clip[i] == 6 for i in inside),
      sorted(set(clip[i] for i in inside)))
u.box["state"] = 3
u.steps(2)
back, back0 = u.passes(), ungrey()
check("the take committed (1 loop): the box's vtable stock's again, both passes byte for byte the unmarked frame",
      e.r32(box) & 0xFFFFFFFF == VT_BOX and back[0] == plain[0] and same_partial(back[1], back0),
      (hex(e.r32(box) & 0xFFFFFFFF), len(diff_px(back0, plain0))))

# the played value (ccvis.c). With the real engine, ccvis.c reads the lane straight from the pool (no call: liverec.h's
# layout, lr_lane_of's lookup written out), so the lane is slot 2's real one, put in the playing state here; with the
# engine's stub, lr_lane_of's answer is a lane laid out the same way
if u.real:
    FAKE = (e.r32(u.lrstate()) & 0xFFFFFFFF) + 0x20 + 128 * (code[1] & 0x3F)
    uc.mem_write(FAKE + 4, struct.pack("<f", 0.25))
    uc.mem_write(FAKE + 19, b"\1")                  # ui PLAYING (the tick leaves an idle lane with no take alone)
    check("the lane slot 2's code names: bound (2), owner pad (0,0) 0x100, Res, slot 2, its generation",
          tuple(uc.mem_read(FAKE + 8, 4))[1:3] == (2, 2) and e.r16(FAKE + 12) == 0x100 and e.r16(FAKE + 14) == RES
          and e.r8(FAKE + 8) == (code[1] >> 6) & 0x7F, bytes(uc.mem_read(FAKE, 20)).hex())
else:
    uc.mem_write(FAKE, struct.pack("<IfBBBBHHBBBB", 0x4C520003, 0.25, 5, 2, 2, 0, 0x100, RES, 1, 1, 0, 1))   # ui PLAYING
    u.box["lane"] = FAKE
(cv_lo, cv_hi), = text_ranges(["ccvis"])
GSUMS = []                                           # ccvis.c's grey sums: the objects it hands stock's FUN_0806fb30
hgs = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: cv_lo <= (uc_.reg_read(UC_ARM_REG_LR) & ~1) < cv_hi and
                  GSUMS.append(bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R0), 0x28))), begin=0x0806FBC6, end=0x0806FBC6)
u.steps(3)
uc.hook_del(hgs)
labs = u.labels_drawn(1, 0)
gsrc = [[struct.unpack("<I", g[8 * j:8 * j + 4])[0] for j in g[0x20:0x24][:min(struct.unpack("<I", g[0x24:0x28])[0], 4)]]
        for g in GSUMS]
check(f"played value (2.7, LIVE REC on the grey needle): the lane plays 0.25 on Res (setting 50.0 %, Amount 100 %), no "
      f"take the engine plays: the label stays the setting's '50.0%' in white (3), no cyan '75.0%'; the grey needle sums "
      f"the engine's object ({len(GSUMS)} sums in 3 frames), none of them reads the lane",
      ("50.0%", 3) in labs and ("75.0%", 5) not in labs and len(GSUMS) >= 3 and not any(FAKE in g for g in gsrc),
      ([x for x in labs if "%" in x[0]][:8], len(GSUMS), [[hex(a) for a in g] for g in gsrc[:3]]))
uc.mem_write(FAKE + 12, struct.pack("<H", 0x105))   # the same lane, another pad's (a pasted pad's copy of its code)
u.steps(3)
labs = u.labels_drawn(1, 0)
check("the lane playing but another pad's (pad (1,1): this pad holds a copy of its code): stock's '50.0%' in white (3)",
      ("50.0%", 3) in labs and ("75.0%", 5) not in labs, [x for x in labs if "%" in x[0]][:8])
uc.mem_write(FAKE + 12, struct.pack("<H", 0x100))
uc.mem_write(FAKE + 19, b"\0")                       # ui: not playing
u.steps(3)
labs = u.labels_drawn(1, 0)
check("not playing: stock's '50.0%' in white (3)", ("50.0%", 3) in labs and ("75.0%", 5) not in labs,
      [x for x in labs if "%" in x[0]][:8])
u.box["lane"] = None

# CPU
lo, hi = u.ui_range
u.box["state"] = 1
u.steps(2)
cpu_armed = u.count_in(lo, hi)
u.box["state"] = 0
uc.mem_write(u.lrstate() + 4, struct.pack("<I", 0)) if not u.real else None

# FX sends and a sequence's page; a pick on stock's own list
for tgt in (0xD9, 0xDA, 0x14E, 0x14F):
    u.open_on(0, tgt)
    check(f"the FX send page (pad (0,0), target {tgt:#x}): list 0x53 counts 23 ('LIVE REC' at 7)",
          u.reg(R_SRC)[3] == 23 and names_of(u, R_SRC)[LR_ROW] == "LIVE REC", u.reg(R_SRC)[3])
u.open_on(0, 0xD9)
n0 = len(u.calls["pick"])
u.turn(0, LR_ROW)
sends = [m for m in u.mods() if m[2] == 0xD9]
check("the send page's pick of row 7 (2.7): LR_CODE_PEND0 (Amount 0 -> 1000), no lr_pick", len(u.calls["pick"]) == n0
      and len(sends) == 1 and sends[0][1] == LR_PEND0 and sends[0][0] == 1000, (u.calls["pick"][n0:], sends))
arm()
sends = [m for m in u.mods() if m[2] == 0xD9]
check("on the send page's stock list (no SEQ / LREC slot there) row 7 is caught, then REC pressed: its reserved lane "
      "bound, the slot's code that lane's (an LREC code), Amount 1000, the page now ours (LREC, Take, Amount)",
      len(u.calls["pick"]) == n0 and len(sends) == 1 and (sends[0][1] & 0xE000) == 0x2000 and
      (sends[0][1] & 0x3F) < 16 and sends[0][0] == 1000 and ids(u.rows())[:3] == [0x53, TAKE_IDS[0], 0x52],
      (u.calls["pick"][n0:], sends, u.rows()))
u.open_on(0x100, 0x86)
check("a sequence's MOD page (ref 0x100, Step Count): list 0x53 counts 17 (LREC not offered where it cannot play)",
      u.reg(R_SRC)[3] == 17, u.reg(R_SRC)[3])
u.open()
u.turn(5, 4)
check("slot 2 to LFO2 (stock's pick): code 5, the Take row gone, its Amount back to 0 (its LIVE REC pick set it from 0 "
      "and no take was recorded on it: nothing left behind, 2.7)", u.slot(2) == (0, 5) and TAKE_IDS[2] not in ids(u.rows()),
      (u.slot(2), u.rows()))
check("R5: stock's index -> code table (0x%08x, 17 entries) never read at index 17; its indexing (0x0809a606) ran with "
      "indices 0..16 only" % codes_tab, not watch["reads"] and watch["idx"] and max(watch["idx"]) <= 16,
      (watch["reads"][:4], sorted(set(watch["idx"]))))

# CPU with no lane in use (the send's LREC slot back to none first: the real engine frees its lane within 16 frames)
u.open_on(0, 0xD9)
u.turn(0, 0)
u.steps(20)
cpu = {}
u.screen(0x2, 0, 0, 4)
cpu["other"] = u.count_in(lo, hi)
u.screen(0x18)
cpu["padview"] = u.count_in(lo, hi)
u.open()
cpu["mod"] = u.count_in(lo, hi)
print(f"     CPU, liverec_ui.c instructions a GUI frame, no lane in use: another screen {cpu['other']}, pad view "
      f"{cpu['padview']}, MOD page {cpu['mod']}; an armed lane on the pad view {cpu_armed}")
check("CPU: no lane in use, at most 4 instructions a frame on another screen and on the pad view (sqp_frame's gate: no "
      "call), 40 on the MOD page (list 0x53); an armed lane on the pad view at most 400", cpu["other"] <= 4 and
      cpu["padview"] <= 4 and cpu["mod"] <= 40 and cpu_armed <= 400, (cpu, cpu_armed))

# ---------------------------------------------------------------- pixels with no LREC slot: against liverec_ui.c stubbed
SCREENS = [("Pads", 0x2, 0, 0), ("Main", 0x18, 0, 0), ("LFO", 0x1A, 0, 0), ("Conf", 0x1C, 0, 0), ("MOD", None, 0, 0),
           ("Mixer", 0x2E, 0, 0), ("Sequence", 0x1F, 0x100, 0), ("FX knobs", 0x23, 0x300, 0)]


def shots(w):
    out = {}
    for name, n, ref, tgt in SCREENS:
        if n is None:
            w.open()
        else:
            w.screen(n, ref, tgt)
        out[name] = w.passes()
    return out


a = LU(True)
b = LU(True, clean=True)
sa, sb = shots(a), shots(b)
check("no LREC slot: every screen's two passes equal the image with liverec_ui.c stubbed: " + ", ".join(sa),
      sa == sb, [k for k in sa if sa[k] != sb[k]])

# ---------------------------------------------------------------- bank 2 erased
z = LU(False)
check("no bank 2: list 0x53 is bank 1's 17 names, the Take ids' registry entries empty",
      names_of(z, R_SRC) == bank1_names and z.reg(R_SRC)[3] == 17 and all(z.reg(i) == (0,) * 7 for i in TAKE_IDS),
      (names_of(z, R_SRC), [z.reg(i) for i in TAKE_IDS]))
z.open()
check("no bank 2: the MOD view's vtable stock's, stock's rows", z.e.r32(z.M) & 0xFFFFFFFF == MOD_VT, hex(z.e.r32(z.M)))
cl = APP + 0x1840
p = z.e.r32(cl + 0x10) & 0xFFFFFFFF
z.uc.mem_write(p + 4, struct.pack("<H", LR_CODE(3, 5)))   # Res slot 0 holds an LREC code
z.screen(0x18)
zv = z.e.r32(z.gui + 0x2B4) & 0xFFFFFFFF
zg = next(g for g in range(8) if z.e.r16(zv + PV_BIG0 + g * 0x3D0 + 0x94) == RES)
zbox = zv + PV_BOX0 + zg * PV_BOX_G + 2 * PV_BOX_K    # slot 0's box
check("no bank 2: an LREC code's box keeps stock's vtable", z.e.r32(zbox) & 0xFFFFFFFF == VT_BOX, hex(z.e.r32(zbox)))

print(f"\n{fails} failure(s)  ({time.time() - t0:.0f} s)")
sys.exit(1 if fails else 0)
