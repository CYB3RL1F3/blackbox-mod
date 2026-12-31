"""GUI frames with modulated FX sends: never dearer than 2.6's (2.7: fx34.c sends, fxsend.c fxs_open_mask / struct
fxs_wl, wt_voice.c pad_table_ix / plain_ix, monitor.c mon_draw).

2.7 lets an LFO / SEQ slot open an FX send at fader 0, which made every GUI frame ask which sends can open. This holds the
owner's rule (no frame dearer than 2.6) where the other suites have few such slots:
  - projects with no slot, LFO 1 on 48 sends, LFO 1 / LFO 2 / LFO 3 / SEQ on 48 and on 64 sends (all 16 pads,
    every range looked at): on the pad grid, the Waveform screen, Mixer 1 and a knob page that shows no grey needle,
    the frame of the switch and the frames after it at most what 2.6 (HEAD 1a1c9c7) gives, frame by frame (BASE: this
    script there, MEASURE=1);
  - the kept answer is never stale: after every random change of the settings it was worked out from (LFO 1's wave and
    depth, LFO 2 / 3's waves: values written in place, a store's entries moved to another place, two entries swapped, a store cut short and back),
    fx34_frame leaves the same open bits, pad mask and gains as with the answer dropped (worked out whole); a frame with
    nothing moved looks up no pad (pad_class);
  - the same rule (BASE2) where only what moved may be worked out again: 4 / 8 / 12 / 16 MOD sequences on 64 sends, one
    and three slots a send; a slot's Amount turned on the MOD page (no send slot at all, one, 64); an LFO's wave or depth
    turned on the knob page (16 and 64 sends); MOD sequences whose steps are all 0 (120, and 4 patterns of 120); the
    frames in which the pads' slots are read as after a load. Left out of it, and held to 2.6's plus a fixed allowance (ONCE):
    the frame in which one edit opens the sends of such a sequence and the one that closes them again, on 64 MOD sends;
  - the kept answer is the whole one after random live edits of slots, LFO settings and six kinds of MOD sequences
    (steps in place, stock's list functions, the MOD editor, the mode bit, a pattern cleared), frame by frame;
  - in real frames (every hook in its order): an edit in the MOD editor opens its send in its own frame; a Source moved to
    another sequence and back, an empty LIVE REC slot beside a SEQ one, more SEQ slots than states, a reset;
  - the FX 3 / FX 4 rows give the same gains whatever the order of their store's entries.
Bank 2 live, FZ + DN as on the unit; instructions, not cycles.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import random
import re
import struct

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR

import fwrig
from fwrig import APP, SCRATCH

SCR = ("2", "0x14@0x0", "0x2e", "0x18@0x21")
# per screen: the frame of the switch, then four more
BASE = {
    "no slot": {"2": [150500, 11173, 11173, 11215, 11215],
                "0x14@0x0": [121522, 12827, 12785, 12785, 12785],
                "0x2e": [219436, 15578, 11956, 15578, 11956],
                "0x18@0x21": [377734, 18121, 18121, 18121, 18163]},
    "LFO 1 x 48": {"2": [148609, 11229, 11229, 11215, 11215],
                   "0x14@0x0": [125891, 12827, 12841, 12841, 12841],
                   "0x2e": [223717, 12444, 16066, 12444, 16066],
                   "0x18@0x21": [359371, 18269, 18269, 18269, 18472]},
    "LFO / SEQ x 48": {"2": [148446, 11229, 11229, 11215, 11215],
                       "0x14@0x0": [125891, 12827, 12841, 12841, 12841],
                       "0x2e": [220095, 16066, 12444, 16066, 12444],
                       "0x18@0x21": [359372, 18270, 18270, 18270, 18256]},
    "LFO / SEQ x 64": {"2": [162065, 11245, 11245, 11245, 11245],
                       "0x14@0x0": [125905, 12841, 12841, 12841, 12841],
                       "0x2e": [234844, 12116, 15738, 12116, 15738],
                       "0x18@0x21": [359372, 18270, 18270, 18270, 18270]},
}
# the scenes of SCENES2 there, the same script (MEASURE=1)
BASE2 = {
    "no send slot": {"Pan's Amount turned": [91206, 91206, 91206]},
    "LFO 2 on one send": {"FX 1 send's Amount turned": [91232, 91232, 91232],
        "Pan's Amount turned": [91320, 91320, 91320]},
    "16 sends, 4 sequences": {"LFO 1 wave turned": [354326, 354326, 354326, 354326],
        "LFO 2 wave turned": [354326, 354326, 354326, 354326], "LFO 1 depth turned": [354326, 354382, 354382, 354382],
        "FX 1 send's Amount turned": [91584, 91584, 91584], "Pan's Amount turned": [91672, 91672, 91672]},
    "64 sends, 1 sequence": {"LFO 1 wave turned": [354382, 354382, 354382, 354382],
        "LFO 2 wave turned": [354382, 354382, 354382, 354382], "LFO 1 depth turned": [354382, 354382, 354382, 354382],
        "FX 1 send's Amount turned": [91584, 91801, 91584], "Pan's Amount turned": [91672, 91672, 91672]},
    "64 sends, 4 sequences": {"2": [161902, 11245, 11245, 11245], "0x14@0x0": [126038, 12841, 12841, 12841],
        "0x2e": [230838, 15738, 12116, 15738], "0x18@0x21": [359448, 18270, 18270, 18270]},
    "64 sends, 8 sequences": {"2": [161685, 11245, 11245, 11245], "0x14@0x0": [125905, 12841, 12841, 12841],
        "0x2e": [230838, 15738, 12116, 15738], "0x18@0x21": [359372, 18270, 18270, 18270]},
    "64 sends, 12 sequences": {"2": [161685, 11245, 11245, 11245], "0x14@0x0": [125905, 12841, 12841, 12841],
        "0x2e": [230838, 15738, 12116, 15738], "0x18@0x21": [359372, 18270, 18270, 18270]},
    "64 sends, 16 sequences": {"2": [161685, 11245, 11245, 11245], "0x14@0x0": [125905, 12841, 12841, 12841],
        "0x2e": [230838, 15738, 12116, 15738], "0x18@0x21": [359372, 18270, 18270, 18270],
        "LFO 1 wave turned": [354382, 354382, 354382, 354382], "LFO 2 wave turned": [354382, 354382, 354382, 354382],
        "LFO 1 depth turned": [354382, 354382, 354382, 354382], "FX 1 send's Amount turned": [91584, 91584, 91584],
        "Pan's Amount turned": [91672, 91672, 91672]},
    "3 slots x 64 sends, 4 sequences": {"2": [161797, 11357, 11357, 11357], "0x14@0x0": [126486, 12953, 12953, 12953],
        "0x2e": [233126, 17002, 13380, 17002], "0x18@0x21": [361289, 18569, 18569, 18569]},
    "3 slots x 64 sends, 8 sequences": {"2": [161797, 11357, 11357, 11357], "0x14@0x0": [126353, 12953, 12953, 12953],
        "0x2e": [233126, 17002, 13380, 17002], "0x18@0x21": [361213, 18569, 18569, 18569]},
    "3 slots x 64 sends, 12 sequences": {"2": [161797, 11357, 11357, 11357],
        "0x14@0x0": [126570, 12953, 12953, 12953], "0x2e": [233126, 17002, 13380, 17002],
        "0x18@0x21": [361213, 18569, 18569, 18569]},
    "3 slots x 64 sends, 16 sequences": {
        "the pads' slots read again": [14758] + [14768] + [14778] + [14724] * 8 + [14748] + [14728] + [14738] + [14708] + [14718] + [11357],
        "2": [161797, 11357, 11357, 11357], "0x14@0x0": [126353, 12953, 12953, 12953],
        "0x2e": [233126, 17002, 13380, 17002], "0x18@0x21": [361213, 18569, 18569, 18569],
        "LFO 1 wave turned": [355424, 355424, 355424, 355424], "LFO 2 wave turned": [355424, 355424, 355424, 355424],
        "LFO 1 depth turned": [355424, 355424, 355424, 355424], "FX 1 send's Amount turned": [92506, 92506, 92506],
        "Pan's Amount turned": [89135, 89135, 89135]},
    "one send, 120 steps at 0": {"2": [148422, 11189, 11189, 11203], "0x14@0x0": [125802, 12785, 12785, 12785],
        "0x2e": [220016, 15603, 12023, 15645], "0x18@0x21": [358531, 18163, 18121, 18121],
        "MOD editor: another step picked": [219310, 219422, 220094, 219800],
        "MOD editor: its value turned": [236235, 239060, 239067, 239081]},
    "one send, 4 x 120 steps at 0": {"2": [148422, 11189, 11203, 11189], "0x14@0x0": [125669, 12785, 12785, 12785],
        "0x2e": [219632, 15645, 12023, 15645], "0x18@0x21": [358455, 18121, 18121, 18121],
        "MOD editor: another step picked": [219688, 220136, 222440, 221936],
        "MOD editor: its value turned": [238351, 244367, 244863, 244783]},
    "64 sends, 4 sequences x 120 steps at 0": {"2": [161902, 11245, 11245, 11245],
        "0x14@0x0": [125905, 12841, 12841, 12841], "0x2e": [231222, 15738, 12116, 15738],
        "0x18@0x21": [359375, 18273, 18273, 18273], "MOD editor: another step picked": [222342, 222454, 222790, 222510],
        "MOD editor: its value turned": [241770, 241777, 241833],
        "MOD editor: its sends open": [238945], "MOD editor: its sends close": [238835]},
    "64 sends, 1 sequence x 120 steps at 0": {"MOD editor: another step picked": [222790, 222790, 222790, 222510],
        "MOD editor: its value turned": [241553, 241777, 241833],
        "MOD editor: its sends open": [238945], "MOD editor: its sends close": [238835]},
    "64 sends, 4 sequences x 4 x 120 steps at 0": {"MOD editor: another step picked": [222790, 222790, 222790, 222510],
        "MOD editor: its value turned": [241553, 241777, 241833],
        "MOD editor: its sends open": [238945], "MOD editor: its sends close": [238835]},
}
# the one frame in which an edit makes a MOD sequence's only step above 0, and the one that puts it back, with every one of the
# 64 sends on MOD (a project made by hand): the sends that follow it open / close, all worked out again. Accepted for 2.7, once an
# edit: 2.6's instructions and at most these on top ({open, close}; just above what is measured)
ONCE = {
    "64 sends, 4 sequences x 120 steps at 0": (3600, 3600),
    "64 sends, 1 sequence x 120 steps at 0": (700, 700),
    "64 sends, 4 sequences x 4 x 120 steps at 0": (11300, 13800),
}
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


PADS = [(r, c) for r in range(4) for c in range(4)]
SENDS = ("fx1send", "fx2send", "fx3send", "fx4send")
MIX = [("fx1send", "lfo1", 500), ("fx2send", "lfo2", -500), ("fx3send", "lfo3", -500), ("fx4send", "seq1g0", 500)]
WAVES = (("lfowave", 4), ("lfoamount", 1000), ("lfo2wave", 4), ("lfo3wave", 4))
SCENES = {"no slot": (PADS[:12], []), "LFO 1 x 48": (PADS[:12], [(d, "lfo1", -500) for d in SENDS]),
          "LFO / SEQ x 48": (PADS[:12], MIX), "LFO / SEQ x 64": (PADS, MIX)}


def project(booted, pads, slots):
    """pads made Sample pads, faders at 0, with those slots; SEQ 1 MOD with a step at the top"""
    x = booted.decode()
    for r, c in pads:
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        prm = m.group(2)
        for k, v in tuple((d, 0) for d in SENDS[:2]) + (WAVES if slots else ()):
            prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
            if not n:
                prm = f'{k}="{v}" ' + prm
        ms = "".join(f'{m.group(1)}<modsource dest="{d}" src="{s}" slot="0" amount="{a}"/>\n' for d, s, a in slots)
        x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\s{r}{c}.wav" type="sample">\n'
                                  f'{m.group(1)}<params {prm}/>\n{ms}')
    if slots:
        cell = '<cell row="0" column="0" layer="1" seqsublayer="0" type="noteseq">'
        m = re.search(re.escape(cell) + r'(\s*<params [^\n]*)dispmode="0"([^\n]*/>\s*)<sequence/>', x)
        x = x.replace(m.group(0), cell + m.group(1) + 'dispmode="3"' + m.group(2) + '<sequence><seqevent step="0" '
                      'type="note" strtks="0" pitch="127" lencount="1" lentks="960"/></sequence>')
    return x.encode()


files = {f"s{r}{c}.wav": fwrig.wav16(48000, seed=1 + r * 4 + c) for r, c in PADS}
s = fwrig.Sim(fwrig.IMAGE, True, files)
assert s.ok, s.b.crashes
e, uc = s.e, s.uc
ran, one, booted = s.save_project()
assert ran and one
s.settle(5)
_ab = s.audio_block


def audio_block(count=400_000_000):
    uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
    return _ab(count)


s.audio_block = audio_block
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
nc, CNT, POLL = {}, {"n": 0, "on": False}, {"ret": 0}


def blk(u, a, sz, _):                          # test_guicost.py's count: the GUI task's, without the DMA2D polls
    if not CNT["on"] or s.b.stage != "gui":
        return
    if a == 0x0807ABC2 and not POLL["ret"]:
        POLL["ret"] = u.reg_read(UC_ARM_REG_LR) & ~1
    if POLL["ret"]:
        if a != POLL["ret"]:
            return
        POLL["ret"] = 0
    n = nc.get((a, sz))
    if n is None:
        n = nc[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
    CNT["n"] += n


def frame():
    CNT["n"], CNT["on"] = 0, True
    assert s.audio_block() and s.disk_step() and s.gui_frame(count=60_000_000), s.b.crashes
    CNT["on"] = False
    s.steps += 1
    return CNT["n"]


got = {}
for name, (pads, slots) in SCENES.items():
    assert s.request_load(project(booted, pads, slots))[0]
    for k in range(60):
        assert s.step(gui=k % 3 == 0), s.b.crashes
    for _ in range(40):                        # every pad's slots read (one a frame), the tables' work done
        assert s.step(True), s.b.crashes
    h = uc.hook_add(UC_HOOK_BLOCK, blk)
    uc.ctl_flush_tb()
    got[name] = {}
    for it in SCR:
        sid, _, sel = it.partition("@")
        if sel:
            uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, int(sel, 0)))
            uc.mem_write(APP + 0x28, struct.pack("<H", int(sel, 0)))
        s.call(0x0809EAEC, APP, int(sid, 0), 0, 0, on="gui")
        got[name][it] = [frame() for _ in range(5)]
    uc.hook_del(h)
    uc.ctl_flush_tb()


# ---- scenes where only what moved may be worked out again (BASE2) ----
def project2(pads, slots_of, seqs, waves=WAVES):
    """as project(): slots_of(pad) -> [(dest, src, slot, amount)]; seqs {n: {pattern: [step values]}}, MOD all"""
    x = booted.decode()
    for r, c in pads:
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        prm = m.group(2)
        for k, v in tuple((d, 0) for d in SENDS[:2]) + waves:
            prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
            if not n:
                prm = f'{k}="{v}" ' + prm
        ms = "".join(f'{m.group(1)}<modsource dest="{d}" src="{q}" slot="{i}" amount="{a}"/>\n'
                     for d, q, i, a in slots_of(r * 4 + c))
        x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\s{r}{c}.wav" type="sample">\n'
                                  f'{m.group(1)}<params {prm}/>\n{ms}')
    for n, pats in seqs.items():
        for l, vals in pats.items():
            cell = f'<cell row="{(n - 1) // 4}" column="{(n - 1) % 4}" layer="1" seqsublayer="{l}" type="noteseq">'
            m = re.search(re.escape(cell) + r'(\s*<params [^\n]*/>\s*)<sequence/>', x)
            t = 960 if len(vals) <= 16 else 240
            ev = "".join(f'<seqevent step="{k}" type="note" strtks="{k * t}" pitch="{v}" lencount="1" lentks="{t}"/>'
                         for k, v in enumerate(vals))
            x = x.replace(m.group(0), cell + re.sub(r'dispmode="\d+"', 'dispmode="3"', m.group(1)) + f"<sequence>{ev}</sequence>")
    return x.encode()


def one_slot(k):                               # 64 sends, a slot each; k sequences
    return lambda p: [("fx1send", "lfo1", 0, 500), ("fx2send", "lfo2", 0, -500), ("fx3send", "lfo3", 0, -500),
                      ("fx4send", f"seq{1 + p % k}g0", 0, 500)]


def three_slots(k):                            # three each: no LFO opens any (UNI: waves 0..1, Amounts down), a SEQ last
    l3 = ("lfo1", "lfo2", "lfo3")
    return lambda p: [y for i, d in enumerate(SENDS) for y in ((d, l3[i % 3], 0, -500), (d, l3[(i + 1) % 3], 1, -500),
                                                              (d, f"seq{1 + (p * 4 + i) % k}g0", 2, 500))]


def msg(cell, pid, v):                         # a pad's setting, through the app's set message
    uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x6E, 0, 0x080CFBA4, cell, 0, pid, v, 0))
    assert s.call(0x080A1718, APP, SCRATCH + 0x7C0)[0]


def slot_write(cell, dest, i, src, amount):    # a modulation slot, as the MOD page writes it: stock's slot put, its message
    uc.mem_write(SCRATCH + 0x900, struct.pack("<IHH", 0x080EAF38, cell, 0))
    st = s.call(0x0809A474, APP, SCRATCH + 0x900)[1] & 0xFFFFFFFF
    uc.mem_write(SCRATCH + 0xA00, struct.pack("<iHHhH", amount, src, dest, i, 0))
    assert s.call(0x08094A98, st, SCRATCH + 0xA00)[0]
    uc.mem_write(SCRATCH + 0xA40, struct.pack("<HHIHHiii", 0x71, 0, 0, cell, 0, dest << 16 | i, 0, 0))
    assert s.call(0x0809A5AC, APP, SCRATCH + 0xA40)[0]


def show(sid, a=0, sel=None):
    if sel is not None:
        uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, sel))
        uc.mem_write(APP + 0x28, struct.pack("<H", sel))
    s.call(0x0809EAEC, APP, sid, a, 0, 0, on="gui")


J3O = {}
for k, v in re.findall(r"#define (J3_\w+) (\([^)]*\)|\S+)", open("src/core/j3.h").read()):
    J3O[k] = eval(re.sub(r"\b(0x[0-9a-fA-F]+|\d+)u\b", r"\1", v), {}, J3O)
FXS_ = (e.r32((e.r32(0x38800F70) & 0xFFFFFFFF) + J3O["J3_PTR_OFFSET"]) & 0xFFFFFFFF) + J3O["J3_FXS"]
SRCS = {"lfo1": 4, "lfo2": 5, "lfo3": 6, **{f"seq{n}g0": 0x4000 | n for n in range(1, 17)}}
DESTS = dict(zip(SENDS, (0xD9, 0xDA, 0x14E, 0x14F)))


def loaded(pads, slots_of, seqs, *_):
    """the app holds that project's slots and steps"""
    for r, c in PADS:
        st = APP + 0x1840 + r * 0xF0 + c * 0x30
        a, n = e.r32(st + 0x10) & 0xFFFFFFFF, e.r16(st + 0x14) & 0xFFFF
        have = [struct.unpack("<iHHh", bytes(uc.mem_read(a + 12 * i, 10))) for i in range(n)]
        want = [(v, SRCS[q], DESTS[d], i) for d, q, i, v in slots_of(r * 4 + c)] if (r, c) in pads else []
        if sorted(x for x in have if x[1] and x[2] in DESTS.values()) != sorted(want):
            return False
    return all(e.r32(APP + 0x1C00 + ((n - 1) // 4) * 0x370 + ((n - 1) % 4) * 0xB0 + 0x18 + 0x2C * l + 4) == len(v)
               for n, ps in seqs.items() for l, v in ps.items())


def load(x, *what):
    """load it; until the app holds it, then until the GUI has read every pad's slots (one a frame) and found none new
    (on the pad grid: on the MOD page it reads that page's pad alone)"""
    s.call(0x0809EAEC, APP, 2, 0, 0, 0, on="gui")
    assert s.request_load(x)[0]
    for k in range(600):
        assert s.step(gui=k % 3 == 0), s.b.crashes
        if k >= 40 and loaded(*what):
            break
    else:
        assert False, "not loaded"
    same, was = 0, b""
    for _ in range(400):                       # fxsend.c struct fxs: scan at + 8, sig[] at + 0x18
        assert s.step(True), s.b.crashes
        now = bytes(uc.mem_read(FXS_ + 0x18, 64)), uc.mem_read(FXS_ + 8, 1)[0]
        same = same + (now[1] != was[1]) if was and now[0] == was[0] else 0
        was = now
        if same >= 34:
            return
    assert False, "the pads' slots are not all read"


def turned(f, vals):
    r = []
    for v in vals:
        f(v)
        r.append(frame())
    return r


def lst(n, l):
    return APP + 0x1C00 + ((n - 1) // 4) * 0x370 + ((n - 1) % 4) * 0xB0 + 0x18 + 0x2C * l


def events(n, l):
    a = lst(n, l)
    pool = e.r32(e.r32(a + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
    return [pool + 0x18 * (e.r16((e.r32(a) & 0xFFFFFFFF) + 2 * i) & 0x3FFF) for i in range(e.r32(a + 4))]


def open_roll(n):                              # sequence n's Piano Roll (test_stepmod.py): the selection, the sequence shown
    for at in (0x10, 0x18):
        uc.mem_write(APP + at, struct.pack("<IH", 0x080EAF38, 0x100 | (n - 1) // 4 << 4 | (n - 1) % 4))
    for sid, k in ((2, 2), (0x12, 4)):
        s.call(0x0809EAEC, APP, sid, 0, 0, 0, on="gui")
        for _ in range(k):
            assert s.step(True), s.b.crashes


def ed_knob(knob, detents):                    # the piano view's knob message (its vtable: stepmod.c's in MOD)
    pv = (e.r32(0x24002E6C) & 0xFFFFFFFF) + 0x45E40
    uc.mem_write(SCRATCH + 0x6C0, struct.pack("<HHIHHHHhH", 0x32, 0, 0x080CFBA4, 0, 0, knob, 0, 400 * detents, 0) + bytes(8))
    assert s.call(e.r32((e.r32(pv) & 0xFFFFFFFF) + 52) & 0xFFFFFFFF, pv, SCRATCH + 0x6C0, on="gui")[0]


UNI = (("lfowave", 5), ("lfoamount", 1000), ("lfo2wave", 5), ("lfo3wave", 5))
MODS = {k: {n: {0: [100] * 16} for n in range(1, k + 1)} for k in (0, 1, 4, 8, 12, 16)}
ZEROS = [0] * 120
SEQ_ALL = lambda k: (lambda p: [(d, f"seq{1 + (i % k)}g0", 0, 500) for i, d in enumerate(SENDS)])
SCENES2 = {                                    # what is measured: b the screens, a the MOD page, c the knob page, e the MOD editor
    "no send slot": ("a", PADS, lambda p: [], {}),
    "LFO 2 on one send": ("a", PADS, lambda p: [("fx1send", "lfo2", 0, 500)] if p == 0 else [], {}),
    "16 sends, 4 sequences": ("ac", PADS, lambda p: one_slot(4)(p) if p < 4 else [], MODS[4]),
    "64 sends, 1 sequence": ("ac", PADS, one_slot(1), MODS[1]),
    **{f"64 sends, {k} sequences": ("b" + "ac" * (k == 16), PADS, one_slot(k), MODS[k]) for k in (4, 8, 12, 16)},
    **{f"3 slots x 64 sends, {k} sequences": ("b" + "acl" * (k == 16), PADS, three_slots(k), MODS[k], UNI) for k in (4, 8, 12, 16)},
    "one send, 120 steps at 0": ("be", PADS[:12], lambda p: [("fx1send", "seq1g0", 0, 500)] if p == 5 else [], {1: {0: ZEROS}}),
    "one send, 4 x 120 steps at 0": ("be", PADS[:12], lambda p: [("fx1send", "seq1g0", 0, 500)] if p == 5 else [],
                                     {1: {l: ZEROS for l in range(4)}}),
    "64 sends, 4 sequences x 120 steps at 0": ("be", PADS, SEQ_ALL(4), {n: {0: ZEROS} for n in range(1, 5)}),
    "64 sends, 1 sequence x 120 steps at 0": ("e", PADS, SEQ_ALL(1), {1: {0: ZEROS}}),
    "64 sends, 4 sequences x 4 x 120 steps at 0": ("e", PADS, SEQ_ALL(4), {n: {l: ZEROS for l in range(4)} for n in range(1, 5)}),
}
OPENS, CLOSES = "MOD editor: its sends open", "MOD editor: its sends close"
got2 = {}
ONLY = os.environ.get("ONLY")                  # (a look at some of them)
for name, (what, *a) in SCENES2.items():
    if ONLY and not re.search(ONLY, name):
        continue
    v = got2[name] = {}
    load(project2(*a), *a)
    h = uc.hook_add(UC_HOOK_BLOCK, blk)
    uc.ctl_flush_tb()
    if "l" in what:                            # as after a load: each pad's slots taken for new ones, one a frame
        for p in range(16):
            a = FXS_ + 0x18 + 4 * p            # fxsend.c struct fxs sig[]
            uc.mem_write(a, struct.pack("<I", e.r32(a) & 0xFFFFFFFF ^ 0x100))
        v["the pads' slots read again"] = [frame() for _ in range(17)]
    if "b" in what:
        for it in SCR:
            sid, _, sel = it.partition("@")
            show(int(sid, 0), 0, int(sel, 0) if sel else None)
            v[it] = [frame() for _ in range(4)]
    if "c" in what:
        show(0x18, 0, 0)
        [frame() for _ in range(3)]
        v["LFO 1 wave turned"] = turned(lambda x: msg(0, 0x8, x), (5, 4, 5, 4))
        v["LFO 2 wave turned"] = turned(lambda x: msg(0, 0x1A9, x), (5, 4, 5, 4))
        v["LFO 1 depth turned"] = turned(lambda x: msg(0, 0xB, x), (901, 902, 0, 903))
    if "a" in what:
        for dest, nm in ((0xD9, "FX 1 send"), (0x5D, "Pan")):
            if name == "no send slot" and dest == 0xD9:
                continue
            show(0x13, dest, 0)
            slot_write(0, dest, 0, 5, 390)
            [frame() for _ in range(3)]
            v[f"{nm}'s Amount turned"] = turned(lambda x: slot_write(0, dest, 0, 5, x), (400, 410, 420))
    if "e" in what:                            # (the value's first turn, the sequence's only step above 0: every send
        open_roll(1)                           # that follows it opens, worked out whole; back to 0: they close. With 64
                                               # sends these two frames are held apart, to ONCE)
        [frame() for _ in range(4)]
        v["MOD editor: another step picked"] = turned(lambda x: ed_knob(0, x), (1, 1, 5, -2))
        up = turned(lambda x: ed_knob(3, x), (1, 40, 3, -2))
        v["MOD editor: its value turned"] = up[a[0] is PADS:]
        if a[0] is PADS:
            v[OPENS], v[CLOSES] = up[:1], turned(lambda x: ed_knob(3, x), (-42,))
    uc.hook_del(h)
    uc.ctl_flush_tb()
if os.environ.get("MEASURE"):
    for nm, g in (("BASE", got), ("BASE2", got2)):
        print(nm + " = {")
        for name, v in g.items():
            print(f'    "{name}": {{' + ",\n        ".join(f'"{k}": {n}' for k, n in v.items()) + "},")
        print("}")
    sys.exit(0)
for name, v in got.items():
    d = {it: [n - b for n, b in zip(v[it], BASE[name][it])] for it in SCR}
    print(f"     {name}: against 2.6 {d}")
    check(f"{name}: every frame of screens {', '.join(SCR)} at most 2.6's instructions",
          all(x <= 0 for it in SCR for x in d[it]), d)

for name, v in got2.items():
    d = {it: [n - b for n, b in zip(v[it], BASE2[name][it])] for it in v}
    worst = {it: max(x) for it, x in d.items()}
    print(f"     {name}: against 2.6, each one's dearest frame {worst}")
    if name in ONCE:
        once = [worst.pop(OPENS), worst.pop(CLOSES)]
        check(f"{name}: the frame in which an edit opens the sends, and the one that closes them, at most {ONCE[name]} instructions "
              f"over 2.6's, once ({once})", len(v[OPENS]) == len(v[CLOSES]) == 1 and all(x <= m for x, m in zip(once, ONCE[name])), once)
    check(f"{name}: every frame ({', '.join(worst)}) at most 2.6's instructions",
          all(len(v[it]) == len(BASE2[name][it]) and x <= 0 for it, x in worst.items()), worst)

# ---- the kept answer against the whole one (project LFO / SEQ x 64) ----
load(project(booted, *SCENES["LFO / SEQ x 64"]), PADS, lambda p: [(d, "seq1g0" if q == "seq1g0" else q, 0, v) for d, q, v in MIX], {})
master = e.r32(0x38800F70) & 0xFFFFFFFF
F34 = (e.r32(master + J3O["J3_PTR_OFFSET"]) & 0xFFFFFFFF) + J3O["J3_FX34"]
WC = master + 0x56800 + 0xC00                  # fxsend.c struct fxs_wc: valid at + 102, needp at + 100
OPEN34 = 0x219C                                # struct fx34: mask at + 4, g[2][16] at + 8, open12 at + 172, open34
FRAME, PC_ = e.sym["fx34_frame"], e.sym["pad_class"] & ~1
looks = [0]
hc = uc.hook_add(UC_HOOK_CODE, lambda *_: looks.__setitem__(0, looks[0] + 1), begin=PC_, end=PC_)


def answer():
    assert s.call(FRAME, on="gui")[0]
    return bytes(uc.mem_read(F34 + 4, 4 + 128)) + bytes(uc.mem_read(F34 + 172, 4)) + bytes(uc.mem_read(F34 + OPEN34, 4))


def store(p):
    return APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30


rng = random.Random(27)
IDS = {0x8: (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 255, 256, -1), 0xB: (0, 1, -1, 300, 1000, -1000, 0x7FFFFFFF, -0x80000000),
       0x1A9: (0, 3, 4, 5, 7, 9, 10, 11, 12, 40, -1), 0x1AD: (0, 3, 4, 5, 7, 9, 10, 11, 12, 40, -1)}
uc.mem_map(SCRATCH + 0x10000, 0x10000)         # moved stores' entries (0x800 bytes a pad, two places)
answer()
looks[0] = 0
answer()
still = looks[0]
check(f"a frame with nothing moved looks up no pad ({still} pad_class calls)", still == 0, still)
bad, kinds, seen = [], {"value": 0, "moved": 0, "swapped": 0, "cut": 0}, set()
for i in range(240):
    p = rng.randrange(16)
    st = store(p)
    ents, n = e.r32(st + 4) & 0xFFFFFFFF, e.r16(st + 0xA) & 0xFFFF
    raw = bytearray(uc.mem_read(ents, 8 * n))
    at = {struct.unpack_from("<H", raw, 8 * k)[0]: k for k in range(n - 1, -1, -1)}
    kind = rng.choice(("value", "value", "value", "moved", "swapped", "cut"))
    if kind == "value":
        for _ in range(rng.randrange(1, 4)):
            k = rng.choice(list(IDS))
            uc.mem_write(ents + 8 * at[k] + 4, struct.pack("<i", rng.choice(IDS[k])))
    elif kind == "moved":
        new = SCRATCH + 0x10000 + 0x800 * (p % 16) + (0x8000 if ents < SCRATCH + 0x18000 else 0)
        assert 8 * n <= 0x800
        if rng.random() < 0.5:                 # ... with another value too
            struct.pack_into("<i", raw, 8 * at[0xB] + 4, rng.choice(IDS[0xB]))
        uc.mem_write(new, bytes(raw))
        if rng.random() < 0.3:                 # what was there means nothing now (else it stays as it was)
            uc.mem_write(ents, b"\xff" * (8 * n))
        uc.mem_write(st + 4, struct.pack("<I", new))
    elif kind == "cut":                        # the store ends before some of them (put back after the look)
        uc.mem_write(st + 0xA, struct.pack("<H", rng.randrange(at[0x8], n)))
    else:
        a, b = at[rng.choice(list(IDS))], rng.randrange(n)
        raw[8 * a:8 * a + 8], raw[8 * b:8 * b + 8] = raw[8 * b:8 * b + 8], raw[8 * a:8 * a + 8]
        uc.mem_write(ents, bytes(raw))
    kinds[kind] += 1
    kept = answer()
    again = answer()
    uc.mem_write(WC + 102, b"\0")              # the answer dropped: worked out whole
    whole = answer()
    seen.add(whole)
    if kept != whole or again != whole:
        bad.append((i, kind, p, kept[:4].hex(), again[:4].hex(), whole[:4].hex()))
    if kind == "cut":
        uc.mem_write(st + 0xA, struct.pack("<H", n))
        kept = answer()
        uc.mem_write(WC + 102, b"\0")
        if kept != answer():
            bad.append((i, "put back", p))
# an entry that changes places with one of the same value, then is written where it is now (its id says so, not its value)
ident = []
for p in range(4):
    st = store(p)
    ents, n = e.r32(st + 4) & 0xFFFFFFFF, e.r16(st + 0xA) & 0xFFFF
    at = {e.r16(ents + 8 * k) & 0xFFFF: k for k in range(n - 1, -1, -1)}
    a, b = ents + 8 * at[0x1A9], ents + 8 * at[0x5D]
    uc.mem_write(a + 4, struct.pack("<i", 4))
    uc.mem_write(b + 4, struct.pack("<i", 4))
    answer()
    x, y = bytes(uc.mem_read(a, 8)), bytes(uc.mem_read(b, 8))
    uc.mem_write(a, y)
    uc.mem_write(b, x)
    before = answer()
    uc.mem_write(b + 4, struct.pack("<i", 5))  # LFO 2's wave Sine -> Sine+: its send (Amount down) can no longer open
    kept = answer()
    uc.mem_write(WC + 102, b"\0")
    ident.append((kept == answer(), kept != before))
check("LFO 2's Wave entry swapped with another setting's of the same value, then turned where it is now: the answer follows",
      all(x and y for x, y in ident), ident)
uc.hook_del(hc)
check(f"the kept answer (open bits, pad mask, gains) is the whole one's after each of {sum(kinds.values())} changes {kinds}, "
      f"and in the frame after it ({len(seen)} different answers)", not bad and len(seen) > 60, bad[:4])

# ---- ... after live edits of the slots, the waves and the sequences ----
J3 = e.r32(master + J3O["J3_PTR_OFFSET"]) & 0xFFFFFFFF
FXS, SM = J3 + J3O["J3_FXS"], J3 + J3O["J3_STEPMOD"]
FXSF = e.sym["fxs_frame"]
SEQN = {1: "steps", 2: "steps at 0", 3: "4 x 120 steps at 0", 4: "no step", 5: "not MOD", 6: "7 steps at 0, one above"}


def mixed(p):
    q = [f"seq{1 + (p + i) % 6}g0" for i in range(4)]
    return [("fx1send", q[0], 0, 500), ("fx2send", "lfo2", 0, -500), ("fx2send", q[1], 1, 300),
            ("fx3send", q[2], 0, (500, -500)[p & 1]), ("fx3send", "lfo1", 2, -400), ("fx4send", q[3], 2, 1000)]


MIXED = (PADS, mixed, {1: {0: [100] * 16, 2: [5]}, 2: {0: [0] * 8, 3: [0] * 4}, 3: {l: ZEROS for l in range(4)}, 4: {0: []},
                       5: {0: [100] * 4}, 6: {1: [0] * 7 + [90]}}, UNI)
load(project2(*MIXED), *MIXED)
uc.mem_write(SM, struct.pack("<I", e.r32(SM) & 0xFFFFFFFF & ~(1 << 4)))


def mod_mask(m):                               # which of the six are MOD. With SEQ 3 among them any step added or taken out
    uc.mem_write(SM, struct.pack("<I", e.r32(SM) & 0xFFFFFFFF & ~0x3F | m))   # has every sequence looked at anew: also without it


def op_value():
    n, l = rng.choice(((1, 0), (1, 2), (2, 0), (2, 3), (6, 1)))
    ev = events(n, l)
    if ev:
        uc.mem_write(rng.choice(ev) + 0x10, struct.pack("<H", rng.choice((0, 0, 100))))


def op_bit():
    uc.mem_write(SM, struct.pack("<I", e.r32(SM) & 0xFFFFFFFF ^ 1 << rng.randrange(6)))


def op_mod():
    mod_mask(rng.choice((0x2F, 0x2B)))


def op_del():
    n, l = rng.randrange(1, 7), rng.randrange(4)
    ev = events(n, l)
    if ev:
        assert s.call(0x08063C08, lst(n, l), e.r32(rng.choice(ev[:3] + ev[-1:]) + 0xC) & 0xFFFFFFFF)[0]


def op_add():
    n, l = rng.randrange(1, 7), rng.randrange(4)
    uc.mem_write(SCRATCH + 0x640, struct.pack("<BBHIIIHHI", 1, 0, 0, 960 * rng.randrange(40), 960, 0, rng.choice((0, 0, 90)), 100, 0))
    assert s.call(0x08063B38, lst(n, l), SCRATCH + 0x640)[0] and s.call(0x08063C58, lst(n, l), APP + 0xE808, 0)[0]


def op_clear():
    n, l = rng.choice((1, 2, 4, 6)), rng.randrange(4)
    assert s.call(0x08063CC0, lst(n, l))[0]


def op_slot():
    st = store(rng.randrange(16))
    a = (e.r32(st + 0x10) & 0xFFFFFFFF) + 12 * rng.randrange(6)
    if rng.random() < 0.5:
        uc.mem_write(a, struct.pack("<i", rng.choice((0, 500, -500, 1000, 1))))
    else:
        uc.mem_write(a + 4, struct.pack("<H", rng.choice((0x4, 0x5, 0x6, 0x4001, 0x4002, 0x4003, 0x4004, 0x4006, 0x4023, 0, 0x8007))))
    if rng.random() < 0.3:                     # two pads' slots before the next look
        op_slot()


def op_wave():
    st = store(rng.randrange(16))
    ents, n = e.r32(st + 4) & 0xFFFFFFFF, e.r16(st + 0xA) & 0xFFFF
    k = rng.choice(list(IDS))
    i = next(i for i in range(n) if e.r16(ents + 8 * i) & 0xFFFF == k)
    uc.mem_write(ents + 8 * i + 4, struct.pack("<i", rng.choice(IDS[k])))


def op_editor():                               # SEQ 3's pattern 1 in the MOD editor: the step picked, its value turned
    ed_knob(0, rng.choice((-3, -1, 2, 5)))
    ed_knob(3, rng.choice((1, 1, -1, 40, -80)))


def step_add(n, l, k, v):
    uc.mem_write(SCRATCH + 0x640, struct.pack("<BBHIIIHHI", 1, 0, 0, 960 * k, 960, 0, v, 100, 0))
    assert s.call(0x08063B38, lst(n, l), SCRATCH + 0x640)[0] and s.call(0x08063C58, lst(n, l), APP + 0xE808, 0)[0]


def both():                                    # the kept answer, and whether it is the whole one's
    a = answer()
    uc.mem_write(WC + 102, b"\0")
    return a, a == answer()


# one thing at a time: a first step above 0 in one pattern of a sequence with none, taken out again; the only steps cleared
one = []
mod_mask(0x2B)
for l in range(4):
    was = both()
    step_add(4, l, 3, 90)
    put = both()
    assert s.call(0x08063C08, lst(4, l), e.r32(events(4, l)[0] + 0xC) & 0xFFFFFFFF)[0]
    out = both()
    one.append((f"SEQ 4 pattern {l + 1}", was[1] and put[1] and out[1], put[0] != was[0], out[0] == was[0]))
assert s.call(0x08063CC0, lst(1, 2))[0]
was = both()
assert s.call(0x08063CC0, lst(1, 0))[0]
out = both()
one.append(("SEQ 1 cleared", was[1] and out[1], out[0] != was[0], True))
for k in range(4):
    step_add(1, 0, k, 100)
mod_mask(0x2F)
check("a sequence with no step given one above 0 in each of its patterns in turn, that step taken out, a sequence's only steps "
      "cleared: the answer follows at once", all(a and b and c for _, a, b, c in one), one)

open_roll(3)
OPS = {op_value: 5, op_bit: 2, op_mod: 2, op_del: 3, op_add: 3, op_clear: 1, op_slot: 8, op_wave: 4, op_editor: 6}
bad, seen, did = [], set(), {}
for i in range(420):
    op = rng.choices(list(OPS), OPS.values())[0]
    op()
    did[op.__name__[3:]] = did.get(op.__name__[3:], 0) + 1
    if op is op_slot:                          # the GUI reads one pad a frame: some of them before the look
        for _ in range(rng.choice((1, 3, 16))):
            assert s.call(FXSF, on="gui")[0]
    kept = answer()
    again = answer()
    uc.mem_write(WC + 102, b"\0")
    whole = answer()
    seen.add(whole)
    if kept != whole or again != whole:
        bad.append((i, op.__name__, kept[:4].hex(), kept[-8:].hex(), whole[-8:].hex()))
    if i % 7 == 6:
        assert s.step(True), s.b.crashes       # a real frame: the editor's changes go to the engine
check(f"the kept answer is the whole one's after each of 420 live edits ({did}; sequences: {SEQN}), and in the frame after it "
      f"({len(seen)} different answers)", not bad and len(seen) > 60, bad[:4])
# SEQ 3's many steps at 0 are not all read every frame; a value written by nobody it knows is seen all the same, soon
uc.mem_write(SM, struct.pack("<I", 0x2F))
for l in range(4):
    for a in events(3, l):
        uc.mem_write(a + 0x10, b"\0\0")
uc.mem_write(WC + 102, b"\0")
answer()
zb = e.r16(WC + 594) & 0xFFFF                  # struct fxs_wc zb: the sequences not read whole every frame
open_roll(3)
one = []
for k in (1, 2, 3):                            # the MOD editor itself: the next step picked, turned up, back to 0
    ed_knob(0, 1)
    was = both()
    ed_knob(3, 40)
    up = both()
    ed_knob(3, -40)
    one.append((was[1] and up[1], up[0] != was[0], both()[1]))
    assert s.step(True), s.b.crashes
check(f"SEQ 3 ({SEQN[3]}: not all read every frame, {zb:#x}) edited in the MOD editor: the answer follows at once",
      zb == 4 and all(all(x) for x in one), (hex(zb), one))
late = []
for l in range(4):
    if not (ev := events(3, l)):
        continue
    uc.mem_write(ev[-1] + 0x10, struct.pack("<H", 77))
    n = next((k for k in range(70) if e.r16(WC + 138) >> 2 & 1 or not answer()), 70)
    late.append(n)
    uc.mem_write(ev[-1] + 0x10, b"\0\0")
    uc.mem_write(WC + 102, b"\0")
    answer()
check(f"a step of SEQ 3 ({SEQN[3]}) written past every stock and editor path: seen within 64 frames ({late})",
      late and max(late) <= 64, late)

# ---- ... in real frames (s.step: every hook in theme.c's order, stepmod_frame before the sends' look) ----
def bits():
    return tuple(e.r32(a) & 0xFFFFFFFF for a in (F34 + 172, F34 + OPEN34, F34 + 4))


def real(n=1):                                 # the open bits and the pad mask n real frames later
    for _ in range(n):
        assert s.step(True), s.b.crashes
    return bits()


def real_both():                               # one frame's kept answer, and whether it is the whole one's
    a = real()
    uc.mem_write(WC + 102, b"\0")
    return a, a == real()


FOLLOW = {0: [("fx1send", "seq1g0", 0, 500), ("fx3send", "seq1g0", 0, 500)], 1: [("fx2send", "seq3g0", 0, 500)],
          2: [("fx4send", "seq12g0", 1, 500)]}
REAL = (PADS, lambda p: FOLLOW.get(p, []), {1: {0: [100] * 16}, 3: {l: [0] * 16 for l in range(4)}, 12: {l: ZEROS for l in range(4)}}, UNI)
load(project2(*REAL), *REAL)
zb = e.r16(WC + 594) & 0xFFFF
open_roll(3)
ed_knob(0, -20)                                # (the first step picked, whichever was)
base = real_both()
one = []


def edited(what, *turns):                      # SEQ 3's send (pad 2 FX 2) in the first frame after them
    for f, *a in turns:
        f(*a)
    uc.mem_write(WC + 599, b"\0")              # (struct fxs_wc turn: the list looked at anyway is SEQ 1's, not this one)
    k, same = real_both()
    one.append((what, same, k[0] >> 3 & 1))


ref = (e.r32(0x24002E6C) & 0xFFFFFFFF) + 0x45E40 + 0xB490 + 4   # the piano view's sequence (stepmod.c V_REF)
shown = lambda n: uc.mem_write(ref, struct.pack("<H", 0x100 | (n - 1) // 4 << 4 | (n - 1) % 4))
for k in (1, 2):
    edited("a step up", (ed_knob, 0, 1), (ed_knob, 3, 40))
    edited("back to 0", (ed_knob, 3, -40))
edited("pattern 3, a step up", (msg, 0x102, 0xC0, 2), (ed_knob, 0, 1), (ed_knob, 3, 40))
in3 = [l for l in range(4) if any(e.r16(a + 0x10) for a in events(3, l))]
edited("back to 0", (ed_knob, 3, -40))
edited("a step up, then pattern 1 shown and a step picked, in one frame", (ed_knob, 0, 1), (ed_knob, 3, 40),
       (msg, 0x102, 0xC0, 0), (ed_knob, 0, 1))
edited("back to 0", (msg, 0x102, 0xC0, 2), (ed_knob, 3, 0), (ed_knob, 0, -1), (ed_knob, 3, -40))
edited("pattern 1 shown", (msg, 0x102, 0xC0, 0))
edited("a step up, then the view shows SEQ 1, in one frame", (ed_knob, 0, 1), (ed_knob, 3, 40), (shown, 1))
left = e.r16(ref) & 0xFFFF                     # (the frames left it there)
shown(3)
edited("back to 0", (ed_knob, 3, -40))
check(f"real frames, SEQ 3 (4 x 16 steps at 0: not all read every frame, {zb:#x}) edited in the MOD editor: its send opens and closes in the edit's own frame",
      zb == 0x804 and base[1] and not base[0][0] >> 3 & 1 and in3 == [2] and left == 0x100
      and all(same and up == ("up" in w) for w, same, up in one), (hex(zb), in3, left, base, one))

# one list a frame in turn: any of the sixteen sequences' (a step written past every stock and editor path)
late = []
for l in range(4):
    a = events(12, l)[-1] + 0x10
    uc.mem_write(a, struct.pack("<H", 77))
    late.append(next((k for k in range(1, 70) if real()[1] >> 5 & 1), 70))
    uc.mem_write(a, b"\0\0")
    uc.mem_write(WC + 102, b"\0")
    real()
check(f"a step of SEQ 12 ({SEQN[3]}) written past every stock and editor path: its send opens within 64 frames ({late})",
      max(late) <= 64 and not real()[1] >> 5 & 1, late)

# a send that follows another sequence and comes back: what was known of the first one is not kept meanwhile
show(0x13, 0xD9, 0)
was = real_both()
slot_write(0, 0x14E, 0, 0, 0)                  # (FX 3's slot off: FX 1 alone follows SEQ 1)
slot_write(0, 0xD9, 0, 0x4002, 500)            # SEQ 2: not MOD
away = real_both()
msg(0x100, 0xB7, 0)                            # SEQ 1 no longer MOD
real(2)
slot_write(0, 0xD9, 0, 0x4001, 500)
back = real_both()
msg(0x100, 0xB7, 3)
again = real_both()
check("a send's Source moved from SEQ 1 to SEQ 2, SEQ 1 made PADS, the Source moved back: closed, open again once it is MOD",
      was[1] and away[1] and back[1] and again[1] and [x[0][0] & 1 for x in (was, away, back, again)] == [1, 0, 0, 1],
      (was, away, back, again))
few, n = [], 0
keep = bytes(uc.mem_read(master + 0x56800 + 0x600, 64))   # (what follows the lists looked at: seqsrc.c's envelopes)
for i in range(40):                            # the Source knob turned back and forth
    slot_write(0, 0xD9, 0, (0x4001, 0x4002)[i & 1], 500)
    k = real()
    n = max(n, sum(uc.mem_read(WC + 596, 2)))   # struct fxs_wc nu, ne: the lists in use, 16 at most
    few.append(k[0] & 1 == 1 - (i & 1))
check(f"... 40 times: the send follows each turn, at most {n} lists looked at a frame", all(few) and n <= 3
      and bytes(uc.mem_read(master + 0x56800 + 0x600, 64)) == keep, (n, few))

# a LIVE REC slot (no take, no lane) on a send at 0: the send is the take's, a SEQ beside it does not open it
slot_write(0, 0xD9, 0, 0x4001, 500)
slot_write(0, 0x14E, 0, 0x4001, 500)
was, one = real_both(), []
slot_write(0, 0xD9, 1, 0x207F, 1000)
one.append(real_both())
for v in (510, 0, 530):                        # ... and the SEQ slot's own Amount turned, that pad's slots alone read again
    slot_write(0, 0xD9, 0, 0x4001, v)
    one.append(real_both())
slot_write(0, 0xD9, 1, 0, 0)
out = real_both()
check("an empty LIVE REC slot beside a MOD SEQ one on FX 1 at fader 0: the send closes and stays closed while the SEQ's "
      "Amount is turned, FX 3 stays open; the slot taken off: open again",
      was[1] and out[1] and was[0][0] & 1 and out[0][0] & 1 and was[0][1] & 1
      and all(same and not b[0] & 1 and b[1] & 1 for b, same in one), (was, one, out))

# more SEQ slots on sends than there are states (seqsrc.c: 32): the ones without one stay silent, their sends closed
FULL = (PADS, three_slots(16), MODS[16], UNI)
load(project2(*FULL), *FULL)
SQ, SX = J3 + J3O["J3_SEQSRC"], J3 + J3O["J3_SEQX"]
after = bytes(uc.mem_read(SX + 24 * 24, 48))   # (what follows the 24 states there: fxedit.h's)


def seq_sends():                               # the sends with a state: struct seqsrc sends, struct ss owner (seqsrc.c)
    m, o = e.r32(SQ + 4) & 0xFFFFFFFF, 0
    for k in range(32):
        if m >> k & 1:
            b = (e.r16(SQ + 12 + 24 * (32 + k) if k < 8 else SX + 24 * (k - 8)) & 0xFFFF) - 0x200
            o |= 1 << b if 0 <= b < 64 else 1 << 64
    return m, o


one = []
for i in range(48):                            # every pad's slots read again, one a frame (as after a load); then pad 16's
    if i == 16:                                # Amounts turned: its slots without a state ask for one each time
        show(0x13, DESTS[SENDS[0]], 0x33)
        real(2)
    if i < 16:
        uc.mem_write(FXS_ + 0x18 + 4 * i, struct.pack("<I", e.r32(FXS_ + 0x18 + 4 * i) & 0xFFFFFFFF ^ 0x100))
    elif i & 1:
        slot_write(0x33, DESTS[SENDS[i >> 1 & 3]], 2, 0x4001 + i % 16, 500 + i)
        assert s.audio_block(), s.b.crashes    # (the engine takes the message)
    assert s.call(FXSF, on="gui")[0]
    a, same = both()
    m, o = seq_sends()
    one.append(m == 0xFFFFFFFF and same and int.from_bytes(a[-8:], "little") == o)
check("64 SEQ slots on sends, 32 states: exactly the sends with a state open, in every frame the slots are read again; nothing "
      "is written after the last state", all(one) and bytes(uc.mem_read(SX + 24 * 24, 48)) == after, one)

# a reset (the J3 block zeroed at boot, the LFOs' bytes as the reset left them): nothing kept from before it counts
load(project2(*MIXED), *MIXED)
real(17)
for k in ("J3_FXS", "J3_SEQSRC", "J3_SEQX", "J3_LREC"):
    uc.mem_write(J3 + J3O[k], bytes(J3O[k + "_BYTES"]))
one, LB = [], master + 0x56800 + 0x5C0         # (what is kept lies in 0x5c0 .. 0x1000 of the LFOs' bytes)
for i in range(20):
    assert s.call(FXSF, on="gui")[0]
    a, keep = answer(), bytes(uc.mem_read(LB, 0xA40))
    uc.mem_write(WC + 102, b"\0")
    one.append((a, a == answer()))
    uc.mem_write(LB, keep)                     # (the frames after it go on from the kept one)
check("after a reset the kept answer is the whole one's in each of the 20 frames the pads' slots are read in "
      f"({len({a for a, _ in one})} different answers)", all(x for _, x in one) and len({a for a, _ in one}) > 5,
      [x for _, x in one])

# ---- the FX 3 / FX 4 rows: one walk, whatever the entries' order ----
SID = [0x150 + q for q in range(12)] + [0x177 + q for q in range(4)]
ROW = APP + 0x2FC0 + 3 * 0x18
uc.mem_map(SCRATCH + 0x20000, 0x1000)
keep = bytes(uc.mem_read(ROW, 0x18))


def gains(ents):
    uc.mem_write(SCRATCH + 0x20000, b"".join(struct.pack("<HHi", *x) for x in ents))
    uc.mem_write(ROW + 4, struct.pack("<I", SCRATCH + 0x20000))
    uc.mem_write(ROW + 0xA, struct.pack("<HH", len(ents), len(ents)))
    assert s.call(FRAME, on="gui")[0]
    return bytes(uc.mem_read(F34 + 8, 64))


bad = []
for i in range(120):
    val = {q: rng.choice((0, 0, 1, 500, 999, 1000)) for q in SID}
    head = [(0x14E, 0, 5)] * rng.randrange(2)
    want = gains(head + [(q, 0, val[q]) for q in SID])
    k = rng.randrange(16)
    order = SID[:]
    how = ("last of a four", "swapped", "shuffled", "twice", "missing")[i % 5]
    if how == "last of a four":                # the fours' last ids change places
        a, b = rng.sample((3, 7, 11, 15), 2)
        order[a], order[b] = order[b], order[a]
    elif how == "swapped":
        a = rng.randrange(16)
        order[a], order[k] = order[k], order[a]
    elif how == "shuffled":
        rng.shuffle(order)
    ents = [(q, 0, val[q]) for q in order]
    if how == "twice":                         # an id again further on: its first entry counts
        a = rng.randrange(4, 16)
        ents = ents[:a] + [(SID[rng.randrange(a)], 0, 777)] + ents[a:]
    elif how == "missing":                     # not in the store: 0
        del ents[k]
        want = want[:4 * k] + bytes(4) + want[4 * k + 4:]
    if gains(head + ents) != want:
        bad.append((i, how, k))
uc.mem_write(ROW, keep)
check("the FX 3 row's gains are each id's first entry's, 0 without one: 120 stores with the sixteen sends in order, two "
      "fours' last ones swapped, any two swapped, shuffled, one twice, one missing", not bad, bad[:6])
check("no crash", not s.b.crashes, s.b.crashes[:2])
print(f"{fails} failed")
sys.exit(1 if fails else 0)
