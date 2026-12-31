"""The modulation Source lists' names and order (2.7, by request): duck.c (bank 1's pad list), patches/duck.py (the
delay / reverb list, the "MOD SEQ" string), src/liverec/liverec_ui.c and src/seqs/seqpage.c (LIVE REC's row, bank 2).

The order asked for: VEL, CC, LFO, LFO2, LFO3, MOD SEQ, LIVE REC, PTCH, KEY, MODW, MVOL, MPAN, ENV, EXP1, EXP2, PUMP, LINR,
"none" first. "SEQ" (V2.3) is named "MOD SEQ", "LREC" (2.6) "LIVE REC". Where LIVE REC is not offered (a sequence's MOD
page; without bank 2) the same without it; the delay / reverb list in the same relative order: none CC MOD SEQ PTCH
MODW MVOL MPAN. 2.12: MAC1, MAC2, MAC3, MAC4 are the last four, in that order, of every list that reaches a sound (pads, Delay, Reverb,
FX 3, FX 4), after LIVE REC and everything else; no other row moves; not in a sequence's. 2.13: SCRIPT right after LIVE REC, after MOD SEQ
where LIVE REC is not listed. A list is UI only: a slot keeps its code (preset.xml its name), so 2.6's codes are the reference here.

Real firmware runs (fwrig.Sim; test_liverec_ui.py's LU rig: test_seqpage.py's Unit, pad (0,0) Res slot 0 SEQ (seq13g5)
and slot 1 LFO2, the DMA2D's fills at register level so the frames are pictures; the real LIVE REC engine). Checked:
  - bank 1: the pad tables (17 names and codes, read by the registration, the knob page, the MOD page and the app) and
    the delay / reverb tables (7) in the order above, with 2.6's code for each source; "MOD SEQ" in stock's old delay /
    reverb name table (0x080eccf4), the 4 bytes after the new names stock's again; the counts 17 / 7; and what
    seqpage.c's lookup relies on: both tables start with code 0, hold each code once and no LREC code;
  - bank 2 live: list 0x53 after boot is bank 1's 17; a pad's page (Cutoff, Res) and its FX 1-4 sends' pages list the
    23 with LIVE REC at row 7, SCRIPT at 8, MAC1 .. MAC4 at 19 .. 22, count 23, and every Source row's own list (what turning it offers) is those
    23; a sequence's MOD page bank 1's 17 (count 17, rows the same); the delay's, reverb's, FX 3's and FX 4's MOD pages list 0x54's 7,
    SCRIPT after MOD SEQ, and the four (12); a macro's own is a list of ten (2.13): none, CC, LFO, MOD SEQ, LIVE REC, SCRIPT, EXP1, EXP2, PUMP, LINR;
  - every row picked, on stock's list (Cutoff: no SEQ / LREC slot) and on ours (Res: a SEQ slot), on a send page, on
    a sequence's page and on the delay cell's page: the slot gets 2.6's code for that source (LIVE REC: LR_CODE_PEND*,
    no lr_pick, its Take row after it), the row then shows the picked row and its name ("Source: MOD SEQ",
    "Source: LIVE REC"), the Source row's list is the page's list;
  - the encoder walk (message 0x32, one detent a row, from both ends, stock's list, ours, a send page; Amount 0, -300,
    500): every row reached stores its code and shows its name, the Amount as it was on every row but LIVE REC (there
    100 % from 0, as 2.6's pick; put back past it), no lr_pick, no lane in use and no reservation left past LIVE REC,
    the permanent allocator moved only by the pool, once (crossing LIVE REC leaves nothing behind); its cost a frame
    (another screen, pad view, MOD page) no dearer than 2.6's picked LIVE REC slot, and 0 with nothing waiting;
  - the REC press: each slot picked LIVE REC has its lane reserved at the pick; the press binds it (the take starts in
    that block) and the frame gives the slot its lane's code (Amount 1000 from 0, -300 kept, the project marked
    changed), a second LIVE REC slot on the same knob "No lane"; a waiting slot is src="lv." in preset.xml and loads back
    waiting;
  - every code written into a slot (as a project load leaves it) then refreshed shows its row and name: stock's list,
    ours, and stock's refresh run by fxsend.c's own call (sqp_src_count, then stock's handler, then the frame);
  - identity: the refresh of a pad page with three codes above LIVE REC's row (PTCH / KEY / LINR; LINR has its Pad row
    under its Source since 2.7, duckpad.h) leaves the list widget byte for byte as stock's own build with a 23-entry
    table (LIVE REC's and SCRIPT's holes at rows 7 and 8) and the 23 names does, but for the Pad row: rows 0..4 (up to LINR's Source) the
    same bytes, row 5 the Pad row (Pad 1), row 6 stock's row 5 (slot 2's Amount: its id, value and text), the count 7
    (6), the selection and scroller the same; the pictures the same but for the 6th row's band (the Pad row where
    stock's list shows slot 2's Amount);
  - fit: every name in the value field ("Source: " + name, the field at x 160..319): its label's box inside the field
    and the text's pixels inside it, on both kinds of list (MOD SEQ, LIVE REC and each duck shape alone on the page:
    their own rows below them); pictures with SRCLIST_SHOTS=<dir>;
  - the path without bank 2: bank 1's 17 / 7 names, stock's MOD view, every row picked gives 2.6's code, shows its row;
    the encoder walk the same (Amount 0 and 500 kept);
  - cost: the MOD page's own work (sqp_frame a frame; the view's refresh, stock's handler included) on pad (0,0) Res
    with PTCH / KEY / MPAN (three codes above LIVE REC's row: stock's list) and with SEQ / KEY / KEY: at most 2.6's
    (HEAD), measured with this counter; with PTCH / KEY / LINR (LINR's Pad row: our list since 2.7) sqp_frame at most
    2.6's and the refresh at most 2.6's MOD SEQ page's (SEQ / KEY / KEY; owner, 27 Dec); the GUI task's stack on an
    edit frame no deeper than 2.6's. Duck slots with their Pad row (owner, 27 Dec: parity with 2.6's MOD SEQ page at
    the same row count): two duck slots + KEY (8 rows) refresh at most 2.6's SEQ / SEQ / KEY page's, three duck slots
    (9 rows) at most 2.6's SEQ x 3 page's, pad 1's codes and per-pad codes alike; sqp_frame and the stack at most
    2.6's page with the same shapes; 2.6's MOD SEQ pages themselves no dearer than on 2.6.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import struct

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_SP

_src = open("tests/liverec/test_liverec_ui.py").read()
exec(compile(_src[:_src.index("# ---------------------------------------------------------------- the Take ids")],
             "test_liverec_ui_head", "exec"))   # LU, Unit, APP, SCRATCH, names_of, str_at, W, H, ...

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


ORDER17 = ["none", "VEL", "CC", "LFO", "LFO2", "LFO3", "MOD SEQ", "PTCH", "KEY", "MODW", "MVOL", "MPAN", "ENV", "EXP1",
           "EXP2", "PUMP", "LINR"]
MACROS = ["MAC1", "MAC2", "MAC3", "MAC4"]              # 2.12: the last four of each list, in this order (owner, 30 Dec)
ORDER23 = ORDER17[:7] + ["LIVE REC", "SCRIPT"] + ORDER17[7:] + MACROS       # 2.13: SCRIPT after LIVE REC (owner, 31 Dec)
FX7 = ["none", "CC", "MOD SEQ", "PTCH", "MODW", "MVOL", "MPAN"]
FX12 = FX7[:3] + ["SCRIPT"] + FX7[3:] + MACROS          # .. after MOD SEQ where LIVE REC is not
MAC10 = ["none", "CC", "LFO", "MOD SEQ", "LIVE REC", "SCRIPT", "EXP1", "EXP2", "PUMP", "LINR"]       # 2.13: a macro's own (owner, 31 Dec)
# 2.6's code for each source (duck.c at 2.6: SEQ = MOD SEQ; LREC = LIVE REC, a lane's code from the engine)
CODE26 = {"none": 0, "VEL": 0xD, "KEY": 0xE, "LFO": 4, "LFO2": 5, "LFO3": 6, "PTCH": 0x19, "MODW": 0x1A, "MVOL": 0x1C,
          "MPAN": 0x1D, "CC": 0x8000, "ENV": 1, "EXP1": 0x12, "EXP2": 0x11, "PUMP": 0x10, "LINR": 0xF, "MOD SEQ": 0x4000,
          "SCRIPT": 0x1110,                                    # 2.13, scr.h SCR_SRC_NONE: no file yet
          "MAC1": 0x13, "MAC2": 0x14, "MAC3": 0x15, "MAC4": 0x16}       # (stock's mod5 .. mod8, which nothing fed before 2.12)
LR_ROW7, CUT, RES, DLY_REF, DLY_FB = 7, 0xC8, 0x11, 0x300, 0x2C
LR_PEND, LR_NOLANE = 0x207F, 0x203F                  # liverec.h: picked LIVE REC (its lane bound at the REC press); no lane
LR_PEND0 = 0x20BF                                    # ... picked with Amount 0 (now 1000; another Source puts the 0 back)
POOL = 0x10820                                       # the pool, taken at the first LIVE REC pick (liverec.h struct lr_pool)
VW = 0xE8 + 0x38                                     # a row's value widget, in the list widget: + i * ROW
SHOTS = os.environ.get("SRCLIST_SHOTS")
if SHOTS:
    os.makedirs(SHOTS, exist_ok=True)
IMG = fwrig.IMAGE
img = open(IMG, "rb").read()
stock = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
B0 = 0x08040000


def w32(buf, a):
    return struct.unpack_from("<I", buf, a - B0)[0]


def cstr(buf, a):
    o = a - B0
    return buf[o:buf.index(b"\0", o)].decode("latin-1") if B0 <= a < B0 + len(buf) else None


def is_lrec(c):
    return (c & 0xE000) == 0x2000


# ======================================================================= bank 1 (the image)
pad_codes, pad_names = w32(img, 0x080B7B00), w32(img, 0x0808CCC0)
fx_codes, fx_names = w32(img, 0x080B7B18), w32(img, 0x0808CCC8)
pc = list(struct.unpack_from("<17H", img, pad_codes - B0)) if B0 <= pad_codes < B0 + len(img) else []
pn = [cstr(img, w32(img, pad_names + 4 * i)) for i in range(17)] if B0 <= pad_names < B0 + len(img) else []
fc = list(struct.unpack_from("<7H", img, fx_codes - B0))
fn = [cstr(img, w32(img, fx_names + 4 * i)) for i in range(7)]
check("bank 1's pad list (registration 0x0808ccc0 / MOD page 0x080b7b00): none VEL CC LFO LFO2 LFO3 MOD SEQ PTCH KEY "
      "MODW MVOL MPAN ENV EXP1 EXP2 PUMP LINR, each with 2.6's code", pn == ORDER17 and pc == [CODE26[n] for n in ORDER17],
      (pn, [hex(c) for c in pc]))
check("...the knob page (names 0x080b6964, codes 0x080b696c) and the app (index -> code 0x0809a69c) read the same tables; "
      "the registration, the knob page and the MOD page count 17",
      w32(img, 0x080B6964) == pad_names and w32(img, 0x080B696C) == pad_codes and w32(img, 0x0809A69C) == pad_codes and
      img[0x0808CB3E - B0:0x0808CB40 - B0] == b"\x11\x21" and img[0x080B67CC - B0] == 0x11 and img[0x080B7994 - B0] == 0x11)
check("bank 1's delay / reverb list (0x54): none CC MOD SEQ PTCH MODW MVOL MPAN, 2.6's codes, the app's table the MOD "
      "page's, count 7", fn == FX7 and fc == [CODE26[n] for n in FX7] and w32(img, 0x0809A6A8) == fx_codes and
      img[0x0808CB52 - B0] == 7 and img[0x080B7996 - B0] == 7, (fn, [hex(c) for c in fc]))
check("'MOD SEQ' (one string, both lists) in stock's old delay / reverb name table at 0x080eccf4; the 4 bytes after the "
      "new names (0x080ecd28, V2.3's 'SEQ') stock's again; no code space (stock's old tables only)",
      cstr(img, 0x080ECCF4) == "MOD SEQ" and pn[6:7] == ["MOD SEQ"] and w32(img, pad_names + 24) == 0x080ECCF4 and
      w32(img, fx_names + 8) == 0x080ECCF4 and img[0x080ECD28 - B0:0x080ECD2C - B0] == stock[0x080ECD28 - B0:0x080ECD2C - B0]
      and fx_codes == 0x080ECCFC and fx_names == 0x080ECD0C)
check("seqpage.c's lookup holds: both tables start with code 0 ('none'), hold each code once and no LREC code "
      "(0x2000..0x3fff)", pc[:1] == [0] and fc[:1] == [0] and len(set(pc)) == 17 and len(set(fc)) == 7 and
      not any(is_lrec(c) for c in pc + fc))

# ======================================================================= bank 2 live
u = LU(True)
e, uc = u.e, u.uc
print(f"     engine: {'real' if u.real else 'stub'}")
codes_tab = e.r32(CODES_LIT) & 0xFFFFFFFF
watch = {"reads": [], "idx": []}
uc.hook_add(UC_HOOK_MEM_READ, lambda uc_, acc, a, sz, v, _: watch["reads"].append(hex(a)),
            begin=codes_tab + 2 * 17, end=codes_tab + 2 * 17 + 1)
uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: watch["idx"].append(uc_.reg_read(UC_ARM_REG_R2)), begin=CODES_IDX,
            end=CODES_IDX)


def src_rows():
    """the Source rows on screen: (row index, value, its text, its own list's names, its count)"""
    out = []
    for i in range(e.r32(u.W + L_COUNT)):
        if e.r16(u.W + i * ROW + ROW_ID) not in (0x53, 0x54):
            continue
        vw = u.W + i * ROW + VW
        nm, cnt = e.r32(vw + 0x158) & 0xFFFFFFFF, e.r32(vw + 0x154)
        out.append((i, e.r32(vw + 0x38), str_at(u, vw + 0x9C + 0x31), [str_at(u, e.r32(nm + 4 * j) & 0xFFFFFFFF)
                                                                       for j in range(cnt)] if nm else [], cnt))
    return out


def cell_slots():
    """the slots of the page's cell (stock's cell getter 0x0809a474 on the page's ref): (amount, code, target, slot) and
    the record's address"""
    cell = u.s.call(0x0809A474, APP, u.M + 0x9E48)[1] & 0xFFFFFFFF
    p, n = e.r32(cell + 0x10) & 0xFFFFFFFF, e.r16(cell + 0x14)
    return [(struct.unpack("<iHHh", bytes(uc.mem_read(p + 12 * i, 10))), p + 12 * i) for i in range(n)]


def slot_of(k):
    """slot k of the page's target: (Amount, code); (0, 0) if the cell has no record for it"""
    tgt = e.r16(u.M + 0x9E50)
    m = [(a, c) for (a, c, d_, sl), _ in cell_slots() if d_ == tgt and sl == k]
    return m[0] if m else (0, 0)


def src_row_of(k):
    """the row index of slot k's Source row on screen"""
    ids_ = [e.r16(u.W + i * ROW + ROW_ID) for i in range(e.r32(u.W + L_COUNT))]
    return [i for i, pid in enumerate(ids_) if pid in (0x53, 0x54)][k]


reg = lambda pid: u.reg(pid)  # noqa: E731
check("after boot list 0x53 is bank 1's 17 (count 17), list 0x54 the delay / reverb 7 (count 7)",
      names_of(u, 0x53) == ORDER17 and reg(0x53)[3] == 17 and names_of(u, 0x54) == FX7 and reg(0x54)[3] == 7,
      (names_of(u, 0x53), names_of(u, 0x54)))


# ---- cost first (the same history on 2.6 and here: a boot, the project): the MOD page's own work, the GUI's stack
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
nc = {}
SC = {"ret": None, "n": 0, "lo": 1 << 32, "entry": set()}


def blk(uc_, a, sz, _):
    if SC["ret"] is None:
        if a not in SC["entry"]:
            return
        SC["ret"] = uc_.reg_read(UC_ARM_REG_LR) & ~1
    elif a == SC["ret"]:
        SC["ret"] = None
        return
    n = nc.get((a, sz))
    if n is None:
        n = nc[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(uc_.mem_read(a, sz)), a)) or 1
    SC["n"] += n


def blk_sp(uc_, a, sz, _):
    if u.s.b.stage == "gui":
        v_ = uc_.reg_read(UC_ARM_REG_SP)
        if v_ < SC["lo"]:
            SC["lo"] = v_


uc.hook_add(UC_HOOK_BLOCK, blk)
uc.hook_add(UC_HOOK_BLOCK, blk_sp)
uc.ctl_flush_tb()


def own(fn_names, run):
    SC["entry"] = {e.sym[n] & ~1 for n in fn_names}
    SC["n"], SC["ret"] = 0, None
    run()
    SC["entry"] = set()
    return SC["n"]


def short_names(on):
    """the names' own length out of the cost: 'SEQ' / 'LREC' (2.6's) in their place while on, the new ones back after"""
    if bytes(uc.mem_read(0x080ECCF4, 8)) in (b"MOD SEQ\0", b"SEQ\0\0\0\0\0"):
        uc.mem_write(0x080ECCF4, b"SEQ\0\0\0\0\0" if on else b"MOD SEQ\0")
    if "txt_lrec" in e.sym and bytes(uc.mem_read(e.sym["txt_lrec"], 9)) in (b"LIVE REC\0", b"LREC\0\0\0\0\0"):
        uc.mem_write(e.sym["txt_lrec"], b"LREC\0\0\0\0\0" if on else b"LIVE REC\0")


def scenario(srcs, ids_out=None):
    x0 = u.xml0.decode()
    ind = re.search(r'\n( *)<modsource dest="res" src="seq13g5"', x0).group(1)
    nm = lambda c: e.cstr(u.s.call(0x0808E3D0, c)[1] & 0xFFFFFFFF) if isinstance(c, int) else c  # noqa: E731
    lines = "".join(f'{ind}<modsource dest="res" src="{nm(sc)}" slot="{k}" amount="500"/>\n' for k, sc in enumerate(srcs))
    xx = re.sub(r'( *<modsource dest="res" src="seq13g5"[^\n]*\n *<modsource dest="res" src="lfo2"[^\n]*\n)',
                lambda mm: lines, x0)
    u.load(xx.encode())
    u.open()
    u.steps(3)
    steady = own(["sqp_frame"], lambda: u.steps(1))
    uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x66, 0, TAG_MSG, 0, 0, 0, 0, 0))
    vt_ = e.r32(u.M) & 0xFFFFFFFF
    refresh = own(["sqp_msg"], lambda: u.tcall(e.r32(vt_ + 0x34) & 0xFFFFFFFE, u.M, SCRATCH + 0x7C0))
    if ids_out is not None:                          # the page's row ids after the refresh (memory reads only)
        ids_out.extend(e.r16(u.W + i * ROW + ROW_ID) for i in range(e.r32(u.W + L_COUNT)))
    SC["lo"] = 1 << 32
    u.turn(src_row_of(1), ORDER23.index("LFO"))
    u.steps(2)
    return steady, refresh, SC["lo"]


gtcb = [e.r32(h_) & 0xFFFFFFFF for i_, h_ in enumerate(fwrig.THREAD_HANDLES)
        if e.r32(fwrig.THREAD_DEFS + 0x14 * i_ + 4) & 0xFFFFFFFF == fwrig.GUI_TASK][0]
GTOP, GLOW = u.s.b.task_stack(fwrig.GUI_TASK), e.r32(gtcb + 0x30) & 0xFFFFFFFF
# 2.6 (HEAD 1a1c9c7, dev build), this counter, these scenarios: sqp_frame's instructions a steady frame, the view's
# refresh (sqp_msg, stock's handler included), the GUI task's depth on the edit frame. The new names are longer: their
# texts cost stock's text code more to make and to draw, which is the names' and not this code's: the check runs with
# 2.6's names in their place (short_names), the real ones printed beside
# PTCH / KEY / LINR: LINR's Pad row (2.7) makes its list ours, which costs a refresh what 2.6's MOD SEQ page costs (owner,
# 27 Dec: the MOD SEQ page's 54,730 is its ceiling; 2.6's own figure for this page, stock's list, was 28,316). PTCH / KEY
# / MPAN is the page with stock's list
BASE = {"ptch_key_linr": (1153, 54730, 2856), "ptch_key_mpan": (1099, 28203, 2856), "seq_modw_env": (1303, 54730, 2856)}
SCEN = {"ptch_key_linr": [0x19, 0xE, 0xF], "ptch_key_mpan": [0x19, 0xE, 0x1D], "seq_modw_env": ["seq3g2", 0x1A, 1]}
real = {k_: scenario(v) for k_, v in SCEN.items()}
short_names(1)
got = {k_: scenario(v) for k_, v in SCEN.items()}
short_names(0)
for k_, (st, rf, lo) in got.items():
    print(f"     cost {k_}: sqp_frame {st} a frame (2.6 {BASE[k_][0]}), refresh {rf} (2.6 {BASE[k_][1]}), GUI stack "
          f"{GTOP - lo} B on the edit frame (2.6 {BASE[k_][2]}) of {GTOP - GLOW}; with the new names {real[k_][:2]}")
check("cost: on pad (0,0) Res with PTCH / KEY / MPAN (stock's list, three rows above LIVE REC's), with PTCH / KEY / LINR "
      "(LINR's Pad row: our list) and with SEQ / MODW / ENV (our list): sqp_frame a steady frame at most 2.6's, the view's "
      "refresh (stock's handler included) at most 2.6's (PTCH / KEY / LINR: at most 2.6's MOD SEQ page's; 2.6's names in "
      "place)",
      all(got[k_][0] <= BASE[k_][0] and got[k_][1] <= BASE[k_][1] for k_ in BASE), got)
check("stack: the GUI task's lowest point on an edit frame of those pages no deeper than 2.6's, 2 KB of its 8 KB left",
      all(GTOP - got[k_][2] <= BASE[k_][2] and got[k_][2] - GLOW >= 2048 for k_ in BASE),
      {k_: GTOP - v[2] for k_, v in got.items()})

# ---- cost: duck slots with their Pad row (2.7) against 2.6's MOD SEQ page with the same row count (owner, 27 Dec: a MOD
# page with duck slots may cost a refresh what 2.6's MOD SEQ page costs, parity at the same row count). Run after the
# pages above (their history as before), in this order on both trees: 2.6's 2-SEQ and 3-SEQ pages, then two duck slots
# + KEY (8 rows) and three duck slots (9 rows), each with pad 1's codes (EXP1 0x12 / EXP2 0x11 / PUMP 0x10) and with
# per-pad codes of the same shapes (mod4p6 / mod3p2 / mod2p11). 2.6 figures (HEAD 1a1c9c7, dev build, this counter,
# this order, 2.6's names in place): (sqp_frame a steady frame, the refresh, the GUI stack on the edit frame). SEQ26:
# 2.6's MOD SEQ pages (8 / 9 rows), the refresh ceiling. DUCK26: 2.6's own page for the same shapes with pad 1's codes
# (stock's six rows; per-pad codes are unknown names on 2.6), the sqp_frame and stack ceiling
SEQ26 = {"seq2x_key": (1347, 56918, 2856), "seq3x": (1517, 59293, 2856)}
DUCK26 = {"exp12_key": (1189, 28384, 2856), "exp_old": (1297, 28613, 2856)}
SCEN2 = {"seq2x_key": ["seq3g2", "seq3g2", 0xE], "seq3x": ["seq3g2", "seq3g2", "seq3g2"],
         "exp12_key": [0x12, 0x11, 0xE], "exp12p_key": ["mod4p6", "mod3p2", 0xE],
         "exp_old": [0x12, 0x11, 0x10], "exp_new": ["mod4p6", "mod3p2", "mod2p11"]}
PAR = {"exp12_key": ("seq2x_key", "exp12_key", 2), "exp12p_key": ("seq2x_key", "exp12_key", 2),
       "exp_old": ("seq3x", "exp_old", 3), "exp_new": ("seq3x", "exp_old", 3)}
ids2 = {k_: [] for k_ in SCEN2}
real2 = {k_: scenario(v) for k_, v in SCEN2.items()}
short_names(1)
got2 = {k_: scenario(v, ids2[k_]) for k_, v in SCEN2.items()}
short_names(0)
# ---- cost: duck slots measured
for k_, (st, rf, lo) in got2.items():
    b_ = SEQ26[k_] if k_ in SEQ26 else (DUCK26[PAR[k_][1]][0], SEQ26[PAR[k_][0]][1], DUCK26[PAR[k_][1]][2])
    print(f"     cost {k_}: sqp_frame {st} a frame (ceiling {b_[0]}), refresh {rf} (ceiling {b_[1]}), GUI stack "
          f"{GTOP - lo} B (ceiling {b_[2]}), rows {len(ids2[k_])}; with the new names {real2[k_][:2]}")
check("cost: 2.6's MOD SEQ pages (SEQ / SEQ / KEY: 8 rows; SEQ x 3: 9 rows): sqp_frame a steady frame, the refresh and the "
      "GUI stack on the edit frame at most 2.6's (2.6's names in place)",
      all(got2[k_][0] <= SEQ26[k_][0] and got2[k_][1] <= SEQ26[k_][1] and GTOP - got2[k_][2] <= SEQ26[k_][2] and
          ids2[k_] == [0x53, 0x1F2, 0x52] * (2 if k_ == "seq2x_key" else 3) + [0x53, 0x52] * (k_ == "seq2x_key")
          for k_ in SEQ26), {k_: (got2[k_][:2], GTOP - got2[k_][2], ids2[k_]) for k_ in SEQ26})


def duck_rows(ids_, n):
    """n duck slots, each with its Pad row under its Source, then KEY's two rows: 2.6's MOD SEQ page's row count"""
    p_ = ids_[1] if len(ids_) > 1 else None
    return p_ not in (0x52, 0x53, 0x1F2) and ids_ == [0x53, p_, 0x52] * n + [0x53, 0x52] * (3 - n)


check("cost: two duck slots + KEY (EXP1 / EXP2, pad 1's codes and pads 6 / 2) and three duck slots (EXP1 / EXP2 / PUMP, "
      "pad 1's codes and pads 6 / 2 / 11), a Pad row under each: the rows of 2.6's MOD SEQ page (8 / 9), the refresh at "
      "most 2.6's MOD SEQ page's with those rows (SEQ / SEQ / KEY, SEQ x 3), sqp_frame a steady frame and the GUI stack "
      "on the edit frame at most 2.6's page with those shapes, 2 KB of the stack left (2.6's names in place)",
      all(duck_rows(ids2[k_], n_) and len(ids2[k_]) == len(ids2[s_]) and got2[k_][1] <= SEQ26[s_][1] and
          got2[k_][0] <= DUCK26[d_][0] and GTOP - got2[k_][2] <= DUCK26[d_][2] and got2[k_][2] - GLOW >= 2048
          for k_, (s_, d_, n_) in PAR.items()),
      {k_: (got2[k_][:2], GTOP - got2[k_][2], ids2[k_]) for k_ in PAR})
u.load(u.xml0)                                       # the rig's own project again: Res slot 0 SEQ, slot 1 LFO2

def page_lists(label, ref, tgt, want, n):
    u.open_on(ref, tgt)
    rs = src_rows()
    check(f"{label}: list 0x53 {'the 23: LIVE REC at row 7, SCRIPT at 8, MAC1 .. MAC4 the last four' if n == 23 else 'the 17'} (count {n}); every Source row's "
          f"own list the same, count {n}", names_of(u, 0x53) == want and reg(0x53)[3] == n and len(rs) == 3 and
          all(r[3] == want and r[4] == n for r in rs), (names_of(u, 0x53), reg(0x53)[3], [(r[0], r[4], r[3][:9]) for r in rs]))


page_lists("pad (0,0) Cutoff (no slot: stock's rows)", 0, CUT, ORDER23, 23)
page_lists("pad (0,0) Res (a SEQ slot: our rows)", 0, RES, ORDER23, 23)
for tgt in (0xD9, 0xDA, 0x14E, 0x14F):
    page_lists(f"pad (0,0) FX send {tgt:#x}", 0, tgt, ORDER23, 23)
page_lists("pad (0,0) Main+'s Cutoff", 0, 0xEB, ORDER23, 23)
page_lists("a sequence's MOD page (ref 0x100, Step Count)", 0x100, 0x86, ORDER17, 17)
FX_PAGES = {"the delay cell's (ref 0x300, Feedback)": (DLY_REF, DLY_FB), "the reverb cell's (0x310, Decay)": (0x310, 0x37),
            "FX 3's (0x330, Crush)": (0x330, 0x166), "FX 4's (0x340, Rate)": (0x340, 0x16A)}
for name, (ref, tgt) in FX_PAGES.items():
    u.open_on(ref, tgt)
    rs = src_rows()
    check(f"{name} MOD page: three Source rows of list 0x54, its 7 names with SCRIPT after MOD SEQ, then MAC1 .. MAC4 (count 12)",
          len(rs) == 3 and all(e.r16(u.W + r[0] * ROW + ROW_ID) == 0x54 and r[3] == FX12 and r[4] == 12 for r in rs),
          [(r[0], r[4], r[3]) for r in rs])
for k, tgt in enumerate((0xC5, 0xC6, 0xC7, 0xDE)):
    u.open_on(0x320, tgt)
    rs = src_rows()
    check(f"MAC{k + 1}'s own MOD page: none, CC, LFO, MOD SEQ, LIVE REC, SCRIPT, EXP1, EXP2, PUMP, LINR (count 10)", len(rs) == 3 and all(r[3] == MAC10 and r[4] == 10 for r in rs), [(r[0], r[4], r[3]) for r in rs])
u.open_on(DLY_REF, DLY_FB)
rs = src_rows()
check("...the delay's after it: its 12 again", len(rs) == 3 and all(r[3] == FX12 and r[4] == 12 for r in rs), [(r[0], r[4], r[3]) for r in rs])


# ---- pick -> code -> row, every row, every kind of page
def pick_all(label, ref, tgt, k, order, codes_ok=None):
    u.open_on(ref, tgt)
    bad, n_lrec = [], 0
    for r, name in enumerate(order):
        npick = len(u.calls["pick"])
        u.turn(src_row_of(k), r)
        a, c = slot_of(k)
        rs = src_rows()
        row = rs[k] if len(rs) > k else None
        if name == "LIVE REC":
            ok_code = c in (LR_PEND, LR_PEND0) and len(u.calls["pick"]) == npick   # a reservation, no lane in use
            n_lrec += 1
        elif name == "MOD SEQ":
            ok_code = (c & 0xC000) == 0x4000 and c < 0x8000
        else:
            ok_code = c == CODE26[name]
        ok_row = row is not None and row[1] == r and row[2] == name and row[3] == order
        if name == "LIVE REC":
            ids_ = [e.r16(u.W + i * ROW + ROW_ID) for i in range(e.r32(u.W + L_COUNT))]
            ok_row = ok_row and ids_[row[0] + 1] in TAKE_IDS if row else False
        if not (ok_code and ok_row):
            bad.append((r, name, hex(c), row[:3] if row else None))
    check(f"{label}: every row picked on slot {k} stores 2.6's code for that source (LIVE REC: LR_CODE_PEND*, no lr_pick, "
          f"its Take row), then shows that row and name, its list the page's", not bad, bad[:4])


pick_all("pad (0,0) Cutoff, stock's list", 0, CUT, 1, ORDER23)
pick_all("pad (0,0) Res, our list (slot 0 SEQ)", 0, RES, 2, ORDER23)
pick_all("pad (0,0) FX send 0xd9", 0, 0xD9, 2, ORDER23)
pick_all("a sequence's MOD page (ref 0x100, Step Count)", 0x100, 0x86, 1, ORDER17)
for name, (ref, tgt) in FX_PAGES.items():
    pick_all(f"{name} MOD page (list 0x54)", ref, tgt, 1, FX12)
pick_all("MAC2's own MOD page", 0x320, 0xC6, 1, MAC10)
check("no pick of a row above LIVE REC's reaches stock's index -> code table past its 17 entries (the indexing at "
      "0x0809a606 never ran with an index above 16)", watch["idx"] and max(watch["idx"]) <= 16 and not watch["reads"],
      (sorted(set(watch["idx"]))[-3:], watch["reads"][:2]))


# ---- the encoder walk (2.7): turning the value encoder applies every row it lands on (stock's list widget: message 0x32,
# 400 a row, each row told to the view as a pick). LIVE REC is row 7, so a walk to any row after it crosses it, and the
# crossing must leave nothing behind: its code LR_CODE_PEND while it is on it (LR_CODE_PEND0 and Amount 100 % from 0, as
# 2.6's pick), the Amount as it was once past it, no lr_pick, no lane in use and no reservation left, no permanent
# memory but the pool once (taken at the first pick: a reserved lane binds in the REC press's block, and the audio task
# never allocates). The first 2.7 build: Amount 0 -> 100 % kept on the next source, a lane each crossing
def detent(k, step):
    r = src_row_of(k)
    for o in (L_ROW, L_SEL):
        uc.mem_write(u.W + o, struct.pack("<I", r))
    uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHHHhH", 0x32, 0, TAG_MSG, 0, 0, 1, 0, 400 * step, 0) + bytes(12))
    vt_ = e.r32(u.M) & 0xFFFFFFFF
    u.tcall(e.r32(vt_ + 0x34) & 0xFFFFFFFE, u.M, SCRATCH + 0x7C0)
    u.steps(2)


def lr_mem():
    """LIVE REC's memory: the pool, the lanes in use, the permanent allocator's top"""
    st_ = u.lrstate()
    return e.r32(st_) & 0xFFFFFFFF, e.r32(st_ + 4) & 0xFFFFFFFF, e.r32(0x2400008C) & 0xFFFFFFFF


def soft_mask():
    return e.r32(u.lrstate() + 24 + 16) & 0xFFFFFFFF  # liverec_eng.c struct lre soft: the lanes reserved


def walk(label, k, start, amount, order=None):
    """slot k from row `start` (its Amount set to `amount` there) one detent at a time to the list's end and back"""
    order = order or ORDER23
    u.turn(src_row_of(k), start)
    if amount:
        u.turn(src_row_of(k) + 1, amount)
    a0 = slot_of(k)[0]
    m0, np0 = lr_mem(), len(u.calls["pick"]) if hasattr(u, "calls") else 0
    seen, bad = [], []
    end = len(order) - 1
    for step in (+1, -1):
        for _ in range(end - start):
            detent(k, step)
            a, c = slot_of(k)
            rs = src_rows()
            r = rs[k][1] if len(rs) > k else -1
            name = order[r] if 0 <= r < len(order) else None
            lrec = name == "LIVE REC"
            if name == "MOD SEQ":
                ok_c = (c & 0xC000) == 0x4000 and c < 0x8000
            else:
                ok_c = c == ((LR_PEND0 if a0 == 0 else LR_PEND) if lrec else CODE26.get(name, -1))
            seen.append(name)
            npk = len(u.calls["pick"]) if hasattr(u, "calls") else 0
            m = lr_mem()
            ok_m = m[1] == m0[1] and (m[2] == m0[2] or (m0[0] == 0 and m[0] and m[2] == m0[2] + POOL)) and \
                (lrec or (soft_mask() == 0 if not m0[1] else True))
            if not (ok_c and a == (1000 if lrec and a0 == 0 else a0) and ok_m and npk == np0 and rs[k][2] == name):
                bad.append((name, hex(c), a, rs[k][2] if len(rs) > k else None, [hex(x) for x in m], npk - np0,
                            hex(soft_mask())))
    check(f"encoder walk, {label}: slot {k} from {order[start]} (Amount {a0}) one detent at a time to {order[end]} and "
          f"back: every row reached ({len(set(seen))}), each stores its code{' (LIVE REC: LR_CODE_PEND*, Amount 100 % from 0)' if order is ORDER23 else ''} "
          f"and shows its name, the Amount {a0} on every other row, no lr_pick, no lane in use and no reservation left "
          f"past LIVE REC, the permanent allocator moved by the pool at most once", not bad and set(seen) >= set(order[start:]),
          bad[:4])


m_walk0 = lr_mem()
u.open_on(0, CUT)
walk("pad (0,0) Cutoff, stock's list, Amount 0", 1, 0, 0)
u.open_on(0, RES)
walk("pad (0,0) Res, our list (slot 0 SEQ), Amount -300", 2, 1, -300)
u.open_on(0, 0xD9)
walk("pad (0,0) FX 1 send, Amount 500", 1, 1, 500)
check("after the walks: the permanent allocator moved by the pool at most (its 0x10820 bytes, once: at the first LIVE REC "
      "pick of the run), no lane in use, no reservation left", lr_mem()[0] != 0 and lr_mem()[1] == 0 and
      lr_mem()[2] == m_walk0[2] + (POOL if m_walk0[0] == 0 else 0) and soft_mask() == 0,
      ([hex(x) for x in lr_mem()], [hex(x) for x in m_walk0], hex(soft_mask())))
u.steps(17)
check("17 frames after the last crossing: nothing of LIVE REC asked for by the frame (no lane in use, no mark: sqp_frame "
      "calls nothing)", e.r8(u.lrstate() + 64) == 0 and lr_mem()[1] == 0, (e.r8(u.lrstate() + 64), lr_mem()[1]))
(ui_lo, ui_hi), (en_lo, en_hi) = text_ranges(["liverec_ui", "liverec_eng"])


def gui_cost():
    """instructions the GUI task runs in liverec_ui.c and liverec_eng.c in one step (one frame)"""
    n = [0]

    def hk(uc_, a, sz, _):
        if u.s.b.stage == "gui":
            n[0] += 1
    hs = [uc.hook_add(UC_HOOK_CODE, hk, begin=lo_, end=hi_ - 1) for lo_, hi_ in ((ui_lo, ui_hi), (en_lo, en_hi))]
    u.steps(1)
    for h_ in hs:
        uc.hook_del(h_)
    return n[0]


u.screen(0x2, 0, 0, 4)
idle_cost = max(gui_cost() for _ in range(3))
u.open_on(0, CUT)
u.turn(src_row_of(1), LR_ROW7)                       # a slot waiting for its REC press (its lane reserved)
wait_cost, wait_max, wait_sum = {}, {}, {}
for nm_, scr in (("other", 0x2), ("padview", 0x18), ("mod", None)):
    if scr is None:
        u.open_on(0, CUT)
    else:
        u.screen(scr, 0, 0, 4)
    cs = [gui_cost() for _ in range(17)]
    wait_cost[nm_], wait_max[nm_], wait_sum[nm_] = sorted(cs)[8], max(cs), sum(cs[1:])
# 2.6 (HEAD 1a1c9c7), lr_frame with the pool taken and no lane in use (its early return): 33 instructions a frame
IDLE26 = 33
# 2.6 (HEAD 1a1c9c7, dev build), this counter, the same pick: the GUI task's instructions a steady frame in
# liverec_ui.c + liverec_eng.c with the LIVE REC slot picked and no take (its lane in use: lr_frame, lrui_marks); its
# peaks (one frame in 16) are 125 more. 2.6 also spent about 50 instructions an audio block on that empty lane
WAIT26 = {"other": 142, "padview": 280, "mod": 233}
PEAK26 = 125
print(f"     cost a GUI frame (liverec_ui.c + liverec_eng.c): nothing waiting {idle_cost}; a slot waiting for its REC "
      f"press (lane reserved), 17 frames: steady {wait_cost}, the most {wait_max} (2.6's pick, steady frames: {WAIT26}, "
      f"its peaks {PEAK26} more)")
check(f"cost: nothing waiting (the pool there since the first pick), {idle_cost} instructions a frame in liverec_ui.c / "
      f"liverec_eng.c (<= {IDLE26}, 2.6 with its pool); a slot waiting for its REC press (its lane reserved) on another "
      f"screen, the pad view and the MOD page: its steady frame no dearer than 2.6's steady frame after its pick, every "
      f"frame no dearer than 2.6's peak (its steady frame + {PEAK26}), its 16 frames together no dearer than 2.6's (its "
      f"steady frame 16 times and its peak once)",
      idle_cost <= IDLE26 and all(wait_cost[k_] <= WAIT26[k_] and wait_max[k_] <= WAIT26[k_] + PEAK26 and
                                  wait_sum[k_] <= 16 * WAIT26[k_] + PEAK26 for k_ in WAIT26),
      (idle_cost, wait_cost, wait_max, wait_sum))
u.open_on(0, CUT)
u.turn(src_row_of(1), 0)
u.steps(17)


# ---- every code written (as a load leaves it), then the page refreshed: its row
def write_code(k, code):
    """slot k's code written in place in the cell's record (as the loader leaves it)"""
    tgt = e.r16(u.M + 0x9E50)
    for (a, c, d_, sl), addr in cell_slots():
        if d_ == tgt and sl == k:
            uc.mem_write(addr + 4, struct.pack("<H", code))
            return True
    return False


def show_all(label, tgt, k, via_fxsend=False):
    u.open_on(0, tgt)
    if not slot_of(k)[1]:
        u.turn(src_row_of(k), ORDER23.index("LFO"))
    bad = []
    for name in ORDER23:
        code = CODE26.get(name, 0x2000 | 5 << 6 | 3)
        if name == "MOD SEQ":
            code = 0x4000 | 2 << 5 | 3
        if not write_code(k, code):
            bad.append((name, "no slot"))
            continue
        if via_fxsend:
            u.s.call(e.sym["sqp_src_count"], u.M) if "sqp_src_count" in e.sym else None
            uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x66, 0, TAG_MSG, 0, 0, 0, 0, 0))
            u.tcall(0x080B7878, u.M, SCRATCH + 0x7C0)
            u.steps(1)
        else:
            u.vmsg(0x34, 0x66)
        rs = src_rows()
        row = rs[k] if len(rs) > k else None
        want = ORDER23.index(name)
        if not (row and row[1] == want and row[2] == name and row[3] == ORDER23):
            bad.append((name, hex(code), row[:3] if row else None))
    check(f"{label}: every source's code written into slot {k} (as a project load leaves it), then refreshed: the row shows "
          "its row of the 23 and its name", not bad, bad[:4])


show_all("pad (0,0) Cutoff, stock's list", CUT, 1)
show_all("pad (0,0) Res, our list (slot 0 SEQ)", RES, 2)
show_all("pad (0,0) Cutoff, stock's refresh called by fxsend.c (sqp_src_count, stock's handler, then the frame)", CUT, 1,
         via_fxsend=True)


# ---- identity: our rows against stock's own build with a 23-entry table and the 23 names (LINR's Pad row: 2.7)
P_MODPAD = 0x107                                                       # seqpage.c: the Pad row's registry list


def lw_rows(n):
    return [bytes(uc.mem_read(u.W + 0xE8 + i * ROW, ROW)) for i in range(n)]


def lw_tail():
    return bytes(uc.mem_read(u.W + 0x9868, 0x30))                     # count, selection, scroller


def row_val(i):
    """row i: its id, its value, its value's text"""
    vw = u.W + i * ROW + VW
    return e.r16(u.W + i * ROW + ROW_ID), e.r32(vw + 0x38), str_at(u, vw + 0x9C + 0x31)


def label_boxes():
    out = []

    def hook(uc_, a, sz, _):
        lab = uc_.reg_read(UC_ARM_REG_R0)
        out.append((bytes(uc_.mem_read(lab + 0x31, 0x20)).split(b"\0")[0].decode("latin-1"),
                    struct.unpack("<4i", uc_.mem_read(lab + 4, 16))))
    hs = [uc.hook_add(UC_HOOK_CODE, hook, begin=a, end=a) for a in (0x080C3D2C, 0x080C3FC6)]
    px = u.passes()
    for h in hs:
        uc.hook_del(h)
    return out, px


u.open_on(0, CUT)
for k, name in enumerate(("PTCH", "KEY", "LINR")):
    u.turn(src_row_of(k), ORDER23.index(name))
uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x66, 0, TAG_MSG, 0, 0, 0, 0, 0))
vt = e.r32(u.M) & 0xFFFFFFFF
u.tcall(e.r32(vt + 0x34) & 0xFFFFFFFE, u.M, SCRATCH + 0x7C0)          # ours: names switch, stock's build, our list
n_new = e.r32(u.W + L_COUNT)
new_ids = [e.r16(u.W + i * ROW + ROW_ID) for i in range(n_new)]
new_r, new_tail, new_rows = lw_rows(7), lw_tail(), src_rows()
new_v = [row_val(i) for i in (5, 6)]
pitch = struct.unpack_from("<i", new_r[4], 8)[0] - struct.unpack_from("<i", new_r[5], 8)[0]   # rows' y, 30 apart
new_labs, new_px = label_boxes()
r53 = u.reg(0x53)
tab23 = pc[:7] + [0xFFFF, 0xFFFE] + pc[7:] + [CODE26[n] for n in MACROS]    # LIVE REC's and SCRIPT's holes: codes no slot holds
uc.mem_write(SCRATCH + 0xA00, struct.pack("<23H", *tab23))
lit, imm = bytes(uc.mem_read(0x080B7B00, 4)), bytes(uc.mem_read(0x080B7994, 2))
uc.mem_write(0x080B7B00, struct.pack("<I", SCRATCH + 0xA00))
uc.mem_write(0x080B7994, b"\x17\x20")                                  # movne r0, #23
uc.ctl_flush_tb()
regp = e.r32(0x2401F4FC) & 0xFFFFFFFF
uc.mem_write(regp + 0x53 * 28 + 8, struct.pack("<II", r53[2], 23))     # the 23 names, count 23
u.tcall(0x080B7878, u.M, SCRATCH + 0x7C0)                              # stock's own handler, nothing of ours
ref_r, ref_tail, ref_rows = lw_rows(6), lw_tail(), src_rows()
ref_v = row_val(5)
ref_px = u.passes()
uc.mem_write(0x080B7B00, lit)
uc.mem_write(0x080B7994, imm)
uc.ctl_flush_tb()
same_tail = new_tail[4:0x20] == ref_tail[4:0x20] and new_tail[0x24:] == ref_tail[0x24:]
check("identity: PTCH / KEY / LINR (rows 9, 10, 18), LINR's Pad row under it: rows 0..4 (up to LINR's Source) byte for "
      "byte as stock's own build with a 23-entry table (holes at rows 7 and 8) and the 23 names, row 5 the Pad row (Pad 1), row 6 "
      "stock's row 5 (slot 2's Amount: id, value, text), the count 7 (stock's 6), selection and scroller the same",
      new_ids == [0x53, 0x52, 0x53, 0x52, 0x53, P_MODPAD, 0x52] and new_r[:5] == ref_r[:5] and
      new_v[0] == (P_MODPAD, 0, "1") and new_v[1] == ref_v and ref_v[0] == 0x52 and same_tail and
      (new_tail[0], new_tail[0x20], ref_tail[0], ref_tail[0x20]) == (7, 7, 6, 6) and [r[1] for r in new_rows] == [9, 10, 18],
      ([hex(i) for i in new_ids], [r[:3] for r in new_rows], [r[:3] for r in ref_rows], new_v, ref_v,
       [k for k in range(5) if new_r[k] != ref_r[k]], same_tail, new_tail[0], ref_tail[0]))
lb = [b for t, b in new_labs if t == "LINR" and b[0] >= 150]
band = (H - lb[0][1] - lb[0][3] + pitch, H - lb[0][1] + pitch) if lb else (0, 0)   # row 5's texts: LINR's, a row lower
dif = [i // W for i in range(len(new_px[1])) if new_px[1][i] != ref_px[1][i]] if len(new_px) > 1 else [-1]
check("...and the pictures the same but for the 6th row's texts (the Pad row where stock's list shows slot 2's Amount): "
      "pass 0 equal, pass 1's differing pixels all in that row's band (LINR's text band one row lower)",
      len(new_px) == len(ref_px) == 2 and new_px[0] == ref_px[0] and dif and all(band[0] <= y < band[1] for y in dif),
      (band, pitch, (min(dif), max(dif)) if dif else None, [sum(a != b for a, b in zip(x, y)) for x, y in zip(new_px, ref_px)]))


# ---- fit: each name in the value field
def png(fb, path):
    from PIL import Image
    pal = [e.r32(0x24000000 + 4 * i) & 0xFFFFFF for i in range(256)]
    im = Image.new("RGB", (W, H))
    pxl = im.load()
    for yy in range(H):
        for xx in range(W):
            c = pal[fb[yy * W + xx]]
            pxl[xx, yy] = ((c >> 16) & 255, (c >> 8) & 255, c & 255)
    im.resize((W * 2, H * 2), Image.NEAREST).save(path)


def both(px):
    return bytes(b or a for a, b in zip(px[0], px[1]))


fit_bad, shown = [], set()
u.open_on(0, CUT)
GROUPS = [(0, 1, 2), (3, 4, 5), (6,), (7,), (8,), (9, 10, 11), (12, 13, 14), (15,), (16,), (17,), (18,), (19, 20, 21), (22,)]   # MOD SEQ, LIVE REC, SCRIPT
for grp in GROUPS:                                   # and each duck shape alone (their own rows below them)
    for k, r in enumerate(grp):
        u.turn(src_row_of(k), r)
    u.steps(2)
    g0 = grp[0]
    labs, px = label_boxes()
    for t, box in labs:
        if t in ORDER23 and box[0] >= 150:
            shown.add(t)
            x, y, w_, h_ = box
            # the text's own pixels: columns where the row's band differs from the same band with the field blank
            if not (160 <= x and x + w_ <= W and 12 * len(t) <= w_):
                fit_bad.append((t, box))
    if SHOTS and g0 in (0, 9, 15):
        png(both(px), os.path.join(SHOTS, f"pad_list_rows_{g0}-{grp[-1]}.png"))
# the picture of the two longest names together, and their pixels inside the field
u.turn(src_row_of(0), ORDER23.index("MOD SEQ"))
u.turn(src_row_of(1), ORDER23.index("LIVE REC"))
u.steps(2)
labs, px = label_boxes()
fb = both(px)
inside = True
for t, box in labs:
    if t in ("MOD SEQ", "LIVE REC") and box[0] >= 150:
        x, y, w_, h_ = box
        y0, pp = H - y - h_, px[1]
        bg = pp[(y0 + 2) * W + W - 2]
        cols = [xx for yy in range(y0 + 1, y0 + h_ - 1) for xx in range(150, W) if pp[yy * W + xx] != bg]
        inside = inside and cols and min(cols) >= 160 and max(cols) <= W - 2 and max(cols) - min(cols) + 1 <= 12 * len(t)
if SHOTS:
    png(fb, os.path.join(SHOTS, "pad_mod_seq_live_rec.png"))
check(f"fit: all 23 names shown in the value field ({len(shown)}), each label's box inside the field (x 160..319) and "
      "wide enough for its text (12 px a character)", len(shown) == 23 and not fit_bad, (sorted(set(ORDER23) - shown),
                                                                                         fit_bad[:4]))
check("fit: 'Source: MOD SEQ' and 'Source: LIVE REC' drawn, their text's pixels inside the field, nothing past x 318",
      inside and {"MOD SEQ", "LIVE REC"} <= {t for t, b in labs}, [(t, b) for t, b in labs if t in ORDER23])
if SHOTS:
    u.open_on(0x100, 0x86)
    u.turn(src_row_of(0), ORDER17.index("MOD SEQ"))
    u.steps(2)
    png(both(u.passes()), os.path.join(SHOTS, "sequence_mod_page.png"))
    u.open_on(DLY_REF, DLY_FB)
    u.turn(src_row_of(0), FX7.index("MOD SEQ"))
    u.steps(2)
    png(both(u.passes()), os.path.join(SHOTS, "delay_mod_page.png"))

# ---- the REC press (2.7): each slot picked LIVE REC has its lane reserved at the pick (the pool at the first); the REC
# press binds it in its block (the take starts there) and the frame gives the slot its lane's code (stock's slot write:
# the project marked changed); a second LIVE REC slot on the same knob "No lane", as 2.6's pick of it
ENG = e.r32(0x2400A9C0 + 0x9A74) & 0xFFFFFFFF        # the engine (lr_tick's: FUN_0804cb1c's [r4 + 0xa74])


def rec_press():
    """REC pressed while playing, as stock's REC press does it (+0x143 rising, playing)"""
    uc.mem_write(ENG + 0x38, b"\1")
    uc.mem_write(ENG + 0x143, b"\0")
    u.steps(2)
    uc.mem_write(ENG + 0x143, b"\1")
    u.steps(2)


def take_names(k):
    """slot k's Take row: (its state's text, ...) or None"""
    ids_ = [e.r16(u.W + i * ROW + ROW_ID) for i in range(e.r32(u.W + L_COUNT))]
    r = src_row_of(k)
    return names_of(u, ids_[r + 1]) if r + 1 < len(ids_) and ids_[r + 1] in TAKE_IDS else None


u.open_on(0, CUT)
u.turn(src_row_of(2), ORDER23.index("LFO2"))
u.turn(src_row_of(2) + 1, -300)
u.turn(src_row_of(1), LR_ROW7)
u.turn(src_row_of(2), LR_ROW7)
m1, np1 = lr_mem(), len(u.calls["pick"])
uc.mem_write(APP + 0x8CC4, b"\0")
before = (slot_of(1), slot_of(2), take_names(1), take_names(2))
check("two slots picked LIVE REC on Cutoff (slot 1 Amount 0, slot 2 Amount -300): slot 1 LR_CODE_PEND0 Amount 1000 "
      "(as 2.6's pick), slot 2 LR_CODE_PEND Amount -300; Take rows 'Empty' (reserved) and 'No lane' (one take a knob); no "
      "lr_pick, no lane in use", before[0] == (1000, LR_PEND0) and before[1] == (-300, LR_PEND) and
      before[2][:1] == ["Empty"] and before[3][:1] == ["No lane"] and len(u.calls["pick"]) == np1 and m1[1] == 0 and
      soft_mask() != 0, (before, [hex(x) for x in m1], hex(soft_mask())))
rec_press()
st_ = u.lrstate()
pool, used, phase = e.r32(st_) & 0xFFFFFFFF, e.r32(st_ + 4) & 0xFFFFFFFF, e.r8(st_ + 8)
a1, c1 = slot_of(1)
a2, c2 = slot_of(2)
lane = pool + 0x20 + 128 * (c1 & 0x3F) if pool else 0
check("REC pressed (playing): slot 1's reserved lane bound and its code written (bound to pad (0,0) Cutoff slot 1), "
      "Amount 1000; slot 2 still waiting ('No lane'), Amount -300 kept; no lr_pick",
      u.calls["pick"][np1:] == [] and is_lrec(c1) and (c1 & 0x3F) < 16 and a1 == 1000
      and lane and e.r8(lane + 9) == 2 and e.r16(lane + 12) == 0x100 and e.r16(lane + 14) == CUT and e.r8(lane + 10) == 1
      and (a2, c2) == (-300, LR_PEND), (u.calls["pick"][np1:], (a1, hex(c1)), (a2, hex(c2))))
check("...nothing allocated at the press (the pool from the first pick), the lane in use, the take started (the audio "
      "task saw the press: no arming while playing), the project marked changed",
      (e.r32(0x2400008C) & 0xFFFFFFFF) - m1[2] in (0, 197632) and used == 1 << (c1 & 0x3F) and phase == 2 and
      e.r8(APP + 0x8CC4) == 1, (hex((e.r32(0x2400008C) & 0xFFFFFFFF) - m1[2]), used, phase))
u.steps(2)
check("...the Take rows while the take records: slot 1 'Armed' (not touched yet), slot 2 'No lane'",
      (take_names(1) or [None])[0] == "Armed" and (take_names(2) or [None])[0] == "No lane", (take_names(1), take_names(2)))
uc.mem_write(ENG + 0x143, b"\0")                     # REC again: the take ends (the hand still: no take)
u.steps(3)
m2 = lr_mem()
u.turn(src_row_of(2), ORDER23.index("PTCH"))
u.turn(src_row_of(2), LR_ROW7)
check("a later pick (lanes and the pool there): LR_CODE_PEND again, Amount kept, no lr_pick, nothing taken",
      slot_of(2) == (-300, LR_PEND) and len(u.calls["pick"]) == np1 and lr_mem()[0] == m2[0] and lr_mem()[2] == m2[2],
      (slot_of(2), [hex(x) for x in lr_mem()]))
# preset.xml: a waiting slot is src="lv." and loads back waiting
x1 = u.save()[2].decode("latin-1")
check("preset.xml: the waiting slot's src=\"lv.\", the bound one's \"lv\" (no take yet), as 2.6 names an empty take",
      re.search(r'<modsource dest="dualfilcutoff" src="lv\." slot="2"', x1) is not None and
      re.search(r'<modsource dest="dualfilcutoff" src="lv" slot="1"', x1) is not None,
      re.findall(r'<modsource dest="dualfilcutoff"[^>]*>', x1))
u.load(x1.encode("latin-1"))
u.open_on(0, CUT)
u.steps(3)
check("loaded back: slot 2 LR_CODE_PEND (Amount -300) 'No lane', slot 1 a lane's code (Amount 1000) 'Empty'",
      slot_of(2) == (-300, LR_PEND) and is_lrec(slot_of(1)[1]) and slot_of(1)[1] != LR_PEND and
      slot_of(1)[0] == 1000 and (take_names(2) or [None])[0] == "No lane" and (take_names(1) or [None])[0] == "Empty",
      (slot_of(1), slot_of(2), take_names(1), take_names(2)))
u.turn(src_row_of(1), 0)
u.turn(src_row_of(2), 0)
u.steps(20)


# ======================================================================= without bank 2
z = LU(False)
e, uc, u = z.e, z.uc, z
check("no bank 2: list 0x53 bank 1's 17 (count 17), list 0x54 the 7 (count 7), the MOD view stock's",
      names_of(z, 0x53) == ORDER17 and z.reg(0x53)[3] == 17 and names_of(z, 0x54) == FX7 and z.reg(0x54)[3] == 7 and
      e.r32(z.M) & 0xFFFFFFFF == MOD_VT, (names_of(z, 0x53), names_of(z, 0x54)))
z.open_on(0, CUT)
bad = []
for r, name in enumerate(ORDER17):
    z.turn(src_row_of(1), r)
    a, c = slot_of(1)
    rs = src_rows()
    row = rs[1] if len(rs) > 1 else None
    ok = (c == CODE26[name]) if name != "MOD SEQ" else c == 0x4000
    if not (ok and row and row[1] == r and row[2] == name and row[3] == ORDER17):
        bad.append((r, name, hex(c), row[:3] if row else None))
check("no bank 2: pad (0,0) Cutoff, stock's six rows: every row picked stores 2.6's code for that source and shows its "
      "row and name, the rows' list bank 1's 17", not bad and len(z.rows()) == 6, bad[:4])
walk("no bank 2, pad (0,0) Cutoff, stock's list, Amount 0", 1, 0, 0, ORDER17)
walk("no bank 2, pad (0,0) Cutoff, stock's list, Amount 500", 1, 1, 500, ORDER17)

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
