"""EUCLID's 64 steps (CYBER2.6, euclid.c steps_fit / write_flag / eu_mode_sent / eu_knobs, stepmod.c), on the
whole firmware (fwrig.Sim: a real boot, bank 2 live, a project of 16 sample pads; test_euclid_live.py's rig).

The owner (25 Dec): "For EUCLID, I'd like to add a limit to 64 steps ... this limit only concerns EUCLID. If we pass from
PAD to EUCLID, we keep 'in memory' the steps after 64, but it's not played and can't be more than 64." / "if go from a
128 to EUCLID it switches to 64".
Checked:
- a pattern layer longer than 64 steps entering EUCLID (the roll's list) gets Step Count 64; its Step Count is kept in the
  layer's own 0x195 (bits 8..), every event byte for byte as it was; the engine gets one Step Count post per layer that
  changed (stock's message 0x39, the layer's index), nothing else (no 0xb7 / 0xbe / 0xc0: no relaunch);
- EUCLID -> PADS: every layer's Step Count back, 0x195 back to 0, the events still byte for byte the originals;
- playing in EUCLID across the 64th step: note-ons, pad notes and audio == stock's own Step Count 64 set by its app set
  FUN_0809fa50 on the same PADS layer (stock plays nothing past its Step Count), and back in PADS == the layer never put
  in EUCLID;
- the pick while the sequence plays (step ~10): note-ons, audio and play-field writes == the run with no pick;
- save in EUCLID, load: 64 shown, the kept 128 there, back to PADS 128; a project saved before (EUCLID with 128
  steps, nothing kept) loads as 64 with 128 kept;
- the Step Count knob (a sequence's screen 0x1f, its step screen 0x17) stops at 64 on a EUCLID sequence (its 0x6e
  posts at most 64, the store 64), turns down as before, and goes past 64 on a PADS sequence as stock;
- EUCLID -> KEYS / MOD / MIDI (the roll's list): each layer's kept Step Count back (128 / 100), 0x195 0; the grid's UNDO
  gives EUCLID back with 64 / 64 and the kept 0x8001 / 0x6400; EUCLID picked again on a Circle Off sequence with a kept
  Step Count stays Circle Off (0x195 2 | 128 << 8, drawn without circles);
- the sequence's screen open while its only EUCLID sequence leaves EUCLID: the knob's top back to 256 (one more eu_knobs
  call, stepmod_frame), 128 turned up: 130 as stock;
- bank 2 erased: the EUCLID flag means nothing (a 128-step sequence with the flag loads and stays 128);
- costs: eu_knobs per GUI frame on the sequence's screen (ceiling), nothing in the audio task (0 instructions a block).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import re
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1

import fwrig

src = open("tests/seqs/test_euclid_live.py").read()
g = {"__name__": "eu64_live", "__file__": __file__}
exec(compile(src[:src.index("# ====================================================================================== bank 2 live")],
             "test_euclid_live_head", "exec"), g)
boot, Rec, hooks, forked, install, engine_list, pat = (g[k] for k in (
    "boot", "Rec", "hooks", "forked", "install", "engine_list", "pat"))
APP, SCRATCH, ENGINE, K = g["APP"], g["SCRATCH"], g["ENGINE"], g["K"]
SYNC, LIST_SET, LIST_CLEAR, STORE_SET = g["SYNC"], g["LIST_SET"], g["LIST_CLEAR"], g["STORE_SET"]
fails = g["fails"]
P_EU, P_COUNT, P_SM, P_LAYER = 0x195, 0x86, 0x88, 0xC0
UNIT = 240                                         # Step Mode off, Step Len 1/16
TAG_MSG, GUI_POST, SETSCREEN, APPSET = 0x080CFBA4, 0x080B5758, 0x0809EAEC, 0x0809FA50
P_MODE, UNDO, VT_SEQ = 0xB7, 0x080988D4, 0x080F0F50
GUI_KNOB_CEILING = 60                              # eu_knobs: GUI instructions a frame on a sequence's screen


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   {detail}"))
    sys.stdout.flush()
    if not ok:
        fails += 1


def ev(pad, step):
    return struct.pack("<BBHIIIHHI", 1, 0, 0x100 | pad, step * UNIT, UNIT, 0x6000 + 256 * pad + step, 0, 0, 0)


VISIBLE = [ev(0, s) for s in (0, 8, 16, 32, 48)] + [ev(2, 12)]
HIDDEN = [ev(1, s) for s in (64, 70, 100, 127)]
LAYER2 = [ev(3, s) for s in (5, 66, 99)]


def layer_setup(v, count0=128, count2=100, flag=0):
    """cell (0, 0): layer 0 = VISIBLE + HIDDEN (Step Count count0), layer 2 = LAYER2 (count2), Step Mode off, the flag,
    sent to the engine as a load sends it (4 layers)"""
    for layer, evs, cnt in ((0, VISIBLE + HIDDEN, count0), (2, LAYER2, count2)):
        st = v.store(0, 0, layer)
        v.tcall(LIST_CLEAR, st + 0x18)
        for b in evs:
            v.uc.mem_write(SCRATCH + 0x640, b)
            v.tcall(LIST_SET, st + 0x18, SCRATCH + 0x640)
        v.tcall(STORE_SET, st, P_COUNT, cnt)
        v.tcall(STORE_SET, st, P_EU, 0)
    v.tcall(STORE_SET, v.store(0, 0), P_SM, 0)
    v.tcall(STORE_SET, v.store(0, 0), P_EU, flag)
    for layer in range(4):
        v.tcall(SYNC, APP, v.ref(0, 0), layer)
    v.steps(2)


def state(v):
    return {k: (v.get(0, 0, P_COUNT, k), v.get(0, 0, P_EU, k) & 0xFFFFFFFF, v.raw(0, 0, k)) for k in range(4)}


def sets_of(rec):
    """the setting posts (message 0x39): (id, value, layer)"""
    return [(struct.unpack_from("<I", m, 0xC)[0], struct.unpack_from("<i", m, 0x10)[0], struct.unpack_from("<H", m, 0x14)[0])
            for m in rec.sets if m[0] == 0x39]


def play_at(v, rel):
    """playing, the playhead rel ticks into the pattern (test_euclid_live.py play, the base set back)"""
    q = v.q
    v.uc.mem_write(q + 0x58, b"\1")
    v.uc.mem_write(q + 0x30, b"\1")
    v.uc.mem_write(q + 0x60, b"\0")
    v.uc.mem_write(q + 0xC20, struct.pack("<I", pat(v)))
    assert v.s.audio_block()
    now = struct.unpack("<q", v.uc.mem_read(ENGINE, 8))[0]
    v.s.call(0x08069C94, 0x24063F00, ENGINE, now & 0xFFFFFFFF, now >> 32, on="audio")
    t = struct.unpack("<q", v.uc.mem_read(0x24063F00, 8))[0]
    v.uc.mem_write(pat(v) + 0x38, struct.pack("<q", t - rel))
    v.uc.mem_write(pat(v) + 0x14, b"\0\0\0\0")


STEPS = 40                                         # GUI steps every variant takes before / at its edit (fair runs)


def counting(v):
    """v.steps counted (the list's presses and picks step the GUI), so every variant can take the same number"""
    real, n = v.steps, [0]

    def steps(k=3):
        n[0] += k
        real(k)
    v.steps, v.nsteps, v.real_steps = steps, n, real


def padded(edit):
    """the edit, then GUI steps up to STEPS in all (the same audio blocks, the same phase, as any other variant)"""
    def f(v_):
        v_.nsteps[0] = 0
        if edit:
            edit(v_)
        assert v_.nsteps[0] <= STEPS, v_.nsteps[0]
        v_.real_steps(STEPS - v_.nsteps[0])
    return f


def run(v, rec, rel, blocks, edit=None, at=K):
    rec.notes.clear(), rec.pads.clear(), rec.writes.clear(), rec.posts.clear(), rec.sets.clear()
    v.steps(2)
    play_at(v, rel)
    rec.on, rec.blk = True, 0
    h = hashlib.sha1()
    out = {}
    for b in range(blocks):
        if b == at:
            rec.sets.clear(), rec.posts.clear()
            padded(edit)(v)
            out["sets"], out["posts"] = sets_of(rec), list(rec.posts)
        if b == at:
            out["audio_ins"] = g["counted"](v, lambda: v.s.audio_block())
        else:
            assert v.s.audio_block(), v.s.b.crashes
        h.update(v.s.out())
        assert v.s.disk_step()
        if b % 4 == 0:
            assert v.s.gui_frame()
        rec.blk += 1
    rec.on = False
    out.update(notes=list(rec.notes), pads=list(rec.pads), writes=list(rec.writes), audio=h.hexdigest())
    return out


def roll_pick(i):
    def f(v_):
        v_.pick(i)
    return f


def stock_count(n, layer=0):
    """stock's own Step Count edit: the app's set (FUN_0809fa50, on the current pattern layer: layer chosen for it, then
    layer 0 current again, as the playing one)"""
    def f(v_):
        v_.tcall(STORE_SET, v_.store(0, 0), P_LAYER, layer)
        v_.tcall(APPSET, APP, v_.ref(0, 0), P_COUNT, n, 0)
        v_.tcall(STORE_SET, v_.store(0, 0), P_LAYER, 0)
        v_.steps(2)
    return f


def pads_of(notes):
    return [(n[0], n[1] & 0xFFFF) for n in notes]


# ====================================================================================== bank 2 live
v = boot(True)
rec = Rec()
hooks(v, rec)
counting(v)
v.uc.hook_add(UC_HOOK_CODE, v._draw_hook, begin=v.e.sym["eu_draw"] & ~1, end=v.e.sym["eu_draw"] & ~1)
has = "eu_knobs" in v.e.sym
check("this build has the 64-step cap (euclid.c eu_knobs)", has)
layer_setup(v)
orig = state(v)
v.open_roll(0, 0)
v.steps(4)

# ---- PADS 128 -> EUCLID -> PADS (the roll's list), stopped
rec.sets.clear()
v.pick(2)
v.steps(4)
e1, s1 = state(v), sets_of(rec)
check("PADS -> EUCLID on a 128-step layer 0 (layer 2: 100 steps): Step Count 64 on both, each layer's 0x195 keeps its own "
      "(layer 0: the flag 1 | 128 << 8, layer 2: 100 << 8), layers 1 / 3 untouched, every event byte for byte as it was",
      e1[0][0] == 64 and e1[2][0] == 64 and e1[0][1] == (1 | 128 << 8) and e1[2][1] == 100 << 8 and
      e1[1] == orig[1] and e1[3] == orig[3] and all(e1[k][2] == orig[k][2] for k in range(4)) and
      v.e.cstr(v.pv + 0xE230 + 0x65) == "EUCLID",
      ({k: e1[k][:2] for k in range(4)}, v.e.cstr(v.pv + 0xE230 + 0x65)))
check("... the engine got exactly one Step Count post per layer that changed (64, layers 0 and 2), no other setting "
      f"(no 0xb7 / 0xbe / 0xc0: no relaunch) {s1}", sorted(s1) == [(P_COUNT, 64, 0), (P_COUNT, 64, 2)], s1)
sc = v.scenes[-1] if v.scenes else bytes(648)
check("the EUCLID screen shows 64 steps (the scene's n, the panel's text)",
      struct.unpack_from("<H", sc)[0] == 64 and sc[632:648].startswith(b"64 steps"),
      (struct.unpack_from("<H", sc)[0], sc[632:648]))
rec.sets.clear()
v.pick(0)
v.steps(4)
p1, s2 = state(v), sets_of(rec)
check("EUCLID -> PADS: every layer as it was before EUCLID (Step Count 128 / 100, 0x195 0, every event byte for byte)",
      p1 == orig, {k: p1[k][:2] for k in range(4)})
check(f"... the engine got the two Step Counts back (128 on layer 0, 100 on layer 2), nothing else {s2}",
      sorted(s2) == [(P_COUNT, 100, 2), (P_COUNT, 128, 0)], s2)

# ---- a Step Count changed in EUCLID stays; Circle Off keeps what is kept
v.pick(2)
v.steps(4)
v.tcall(APPSET, APP, v.ref(0, 0), P_COUNT, 48, 0)      # stock's set, the current layer (0)
v.steps(2)
v.notify(2, 0x7E1)                                     # EDIT's Circle Off (flag 2)
k2 = state(v)
sc_off = v.scenes[-1] if v.scenes else bytes(648)
v.pick(2)                                              # EUCLID picked again on this Circle Off sequence
v.steps(4)
k3 = state(v)
sc_re = v.scenes[-1] if v.scenes else bytes(648)
check("... Circle Off with a kept Step Count draws without the guide circles (scene circles 0), and EUCLID picked again "
      "keeps it: 0x195 still 2 | 128 << 8 (the flag is 0x195's low byte only), Step Count 48, still drawn without circles",
      k3[0][1] == (2 | 128 << 8) and k3[0][0] == 48 and sc_off[7] == 0 and sc_re[7] == 0,
      (hex(k3[0][1]), k3[0][0], sc_off[7], sc_re[7]))
v.pick(0)
v.steps(4)
p2 = state(v)
check("in EUCLID: Circle Off keeps the kept Step Count (0x195 = 2 | 128 << 8); layer 0 set to 48 there, then PADS: layer "
      "0 stays 48 (a length chosen in EUCLID stays), layer 2 gets its 100 back, 0x195 0 on both",
      k2[0][1] == (2 | 128 << 8) and p2[0][0] == 48 and p2[2][0] == 100 and p2[0][1] == 0 and p2[2][1] == 0,
      (k2[0][:2], p2[0][:2], p2[2][:2]))
layer_setup(v)


# ---- EUCLID -> KEYS / MOD / MIDI (the roll's list): the kept Step Counts back; the grid's UNDO gives EUCLID's 64 back
def leave_to(i):
    def f():
        layer_setup(v)
        v.open_roll(0, 0)
        v.steps(4)
        v.pick(2)
        v.steps(4)
        e = state(v)
        v.pick(i)
        v.steps(4)
        o = state(v), v.get(0, 0, P_MODE)
        v.tcall(UNDO, APP)
        v.steps(4)
        u = state(v), v.get(0, 0, P_MODE)
        return e, o, u
    return forked(f)


for i, name, mode in ((1, "KEYS", 1), (3, "MOD", 3), (4, "MIDI", 2)):
    e, (o, om), (u, um) = leave_to(i)
    check(f"EUCLID (layer 0: 128 kept, layer 2: 100 kept) -> {name} (the roll's list): mode {om}, Step Count 128 / 100 back, "
          f"0x195 0 on layers 0 and 2 (layer 0: {o[0][:2]}, layer 2: {o[2][:2]})",
          e[0][:2] == (64, 1 | 128 << 8) and e[2][:2] == (64, 100 << 8) and om == mode and o[0][:2] == (128, 0)
          and o[2][:2] == (100, 0), (e[0][:2], e[2][:2], om, o[0][:2], o[2][:2]))
    check(f"... the grid's UNDO: EUCLID again (mode {um}) with Step Count 64 / 64 and the kept 0x8001 / 0x6400 "
          f"(layer 0: {u[0][:2]}, layer 2: {u[2][:2]})",
          um == 0 and u[0][:2] == (64, 1 | 128 << 8) and u[2][:2] == (64, 100 << 8), (um, u[0][:2], u[2][:2]))

# ---- playing: hidden steps silent in EUCLID, == stock's own Step Count 64
REL_END = 64 * UNIT - 40                              # 40 ticks before step 65 (about 8 blocks at 120 BPM)
N_END = 48


def eu_from_pads(v_):
    v_.pick(2)
    v_.steps(4)


def stock64(v_):
    stock_count(64, 0)(v_)
    stock_count(64, 2)(v_)


def eu_and_back(v_):
    eu_from_pads(v_)
    v_.pick(0)
    v_.steps(4)


E = forked(lambda: (padded(eu_from_pads)(v), run(v, rec, REL_END, N_END))[1])
S = forked(lambda: (padded(stock64)(v), run(v, rec, REL_END, N_END))[1])
P = forked(lambda: (padded(None)(v), run(v, rec, REL_END, N_END))[1])
check("playing in EUCLID across the 64th step: every note-on and the audio == the same PADS layer with stock's own Step "
      "Count 64 (the hidden steps play as stock plays steps past its Step Count: not at all)",
      E["notes"] == S["notes"] and E["audio"] == S["audio"] and len(E["notes"]) > 0,
      (pads_of(E["notes"])[:4], pads_of(S["notes"])[:4], pads_of(P["notes"])[:4]))
check("... and the pad notes (the router's) == stock's too",
      E["pads"] == S["pads"] and len(E["pads"]) > 0, (len(E["pads"]), len(S["pads"])))
B = forked(lambda: (padded(eu_and_back)(v), run(v, rec, REL_END, N_END))[1])
check("back in PADS the hidden steps play again: every note-on, pad note and the audio == the layer never put in EUCLID",
      B["notes"] == P["notes"] and B["pads"] == P["pads"] and B["audio"] == P["audio"], (pads_of(B["notes"])[:4],))

# ---- the pick while it plays (step ~10): no relaunch, nothing heard differs
REL_MID, N_MID = 10 * UNIT, 64
A = forked(lambda: run(v, rec, REL_MID, N_MID))
X = forked(lambda: run(v, rec, REL_MID, N_MID, edit=eu_from_pads))
check("PADS -> EUCLID picked while the 128-step sequence plays (step 11): every note-on, the audio and every play-field "
      "write == the run with no pick (no relaunch, no cut); only the two Step Count posts reach the engine "
      f"{X['sets']}", X["notes"] == A["notes"] and X["audio"] == A["audio"] and X["writes"] == A["writes"] and
      sorted(X["sets"]) == [(P_COUNT, 64, 0), (P_COUNT, 64, 2)],
      (len(X["notes"]), len(A["notes"]), X["audio"] == A["audio"], X["writes"][:3], A["writes"][:3], X["sets"]))
check(f"audio: the block with the pick runs {X['audio_ins']:,} instructions, the run with no pick {A['audio_ins']:,} "
      "(nothing added in the audio task)", X["audio_ins"] == A["audio_ins"], (X["audio_ins"], A["audio_ins"]))


# ---- save in EUCLID, load
def save_load(v_, edit_xml=None):
    v_.s.call(0x08090704, v_.e.r32(fwrig.DISK_OBJ + 0x2BC) & 0xFFFFFFFF, APP + 0x1840)   # Save: the live project
    x = v_.s.save_project()[2].decode()
    if edit_xml:
        x = edit_xml(x)
    assert v_.s.request_load(x.encode())[0]
    for _ in range(80):
        assert v_.s.step(gui=True), v_.s.b.crashes
    return x


def sl_case():
    eu_from_pads(v)
    x = save_load(v)
    a = state(v)
    v.open_roll(0, 0)
    v.steps(4)
    hdr = v.e.cstr(v.pv + 0xE230 + 0x65)
    v.pick(0)
    v.steps(4)
    return x, a, hdr, state(v)


def noid(evs):
    return [e_[:0xC] + e_[0x10:] for e_ in evs]   # the loader numbers the events again (the XML has no id)


x, a, hdr, b = forked(sl_case)
check("saved in EUCLID, loaded: Step Count 64 (layers 0 and 2), the flag and the kept 128 / 100 there, the header EUCLID, "
      "every event byte for byte; then PADS: 128 / 100 and the hidden events, as before EUCLID",
      a[0][0] == 64 and a[2][0] == 64 and a[0][1] == (1 | 128 << 8) and a[2][1] == 100 << 8 and hdr == "EUCLID" and
      all(noid(a[k][2]) == noid(orig[k][2]) for k in range(4)) and b[0][0] == 128 and b[2][0] == 100 and b[0][1] == 0 and
      all(noid(b[k][2]) == noid(orig[k][2]) for k in range(4)),
      ({k: a[k][:2] for k in range(4)}, hdr, {k: b[k][:2] for k in range(4)}))


def old_project():
    layer_setup(v, flag=1)                             # as a project from before: EUCLID, 128 steps, nothing kept
    save_load(v)
    return state(v)


o = forked(old_project)
check("a project saved before (EUCLID with 128 / 100 steps, nothing kept) loads as 64 / 64, the 128 / 100 kept",
      o[0][0] == 64 and o[2][0] == 64 and o[0][1] == (1 | 128 << 8) and o[2][1] == 100 << 8,
      {k: o[k][:2] for k in range(4)})


# ---- the Step Count knob
def knob_on(scr, flag, start, counts, turns=2, kn=1):
    def f():
        layer_setup(v, count0=start, flag=0)
        if flag:
            v.open_roll(0, 0)
            v.steps(4)
            v.pick(2)
            v.steps(4)
        for at in (0x10, 0x18):
            v.uc.mem_write(APP + at, struct.pack("<IH", 0x080EAF38, 0x100))
        v.tcall(SETSCREEN, APP, 2, 0, 0)
        v.steps(3)
        v.tcall(SETSCREEN, APP, scr, 0, 0)
        v.steps(4)
        view = v.e.r32(v.gui + 0x2B4) & 0xFFFFFFFF
        posts = []

        def ph(uc, a_, sz, d):
            if uc.reg_read(UC_ARM_REG_R0) == view:
                m = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 24))
                if struct.unpack_from("<H", m)[0] == 0x6E and struct.unpack_from("<I", m, 12)[0] == P_COUNT:
                    posts.append(struct.unpack_from("<i", m, 16)[0])
        h = v.uc.hook_add(UC_HOOK_CODE, ph, begin=0x080AED14, end=0x080AED14)
        for _ in range(turns):
            v.uc.mem_write(SCRATCH + 0x6C0, struct.pack("<HHIHHhHhH", 0x32, 0, TAG_MSG, 0x100, 0, kn, 0, counts, 0)
                           + bytes(12))
            v.tcall(0x080AED32, view, SCRATCH + 0x6C0)
            v.steps(3)
        v.uc.hook_del(h)
        knob = view + (0xA08 if scr != 0x17 else 0xE90)
        return posts, v.get(0, 0, P_COUNT), v.e.r16(knob + 0x14), v.e.r32(knob + 0x150)
    return forked(f)


for scr, name in ((0x1F, "the sequence's screen (0x1f)"),):
    up = knob_on(scr, 1, 128, 400)
    check(f"{name}, a EUCLID sequence (128 -> 64): Step Count's knob turned up twice stays at 64 (0x6e posts {up[0]}, "
          f"the store {up[1]}, the knob's top {up[3]})",
          up[2] == P_COUNT and all(p <= 64 for p in up[0]) and up[1] == 64 and up[3] == 64, up)
    dn = knob_on(scr, 1, 128, -400)
    check(f"{name}, a EUCLID sequence: turned down twice: 62 (posts {dn[0]})", dn[1] == 62, dn)
    pu = knob_on(scr, 0, 64, 400)
    check(f"{name}, a PADS sequence at 64: turned up twice: 66, as stock (posts {pu[0]}, the knob's top {pu[3]})",
          pu[1] == 66 and pu[3] == 256, pu)


st_eu, st_pads = knob_on(0x17, 1, 128, 0, turns=0), knob_on(0x17, 0, 128, 0, turns=0)
check(f"its step screen (0x17): Step Count's row knob (the same widget class and range setter as 0x1f's) ranges to "
      f"64 on a EUCLID sequence (top {st_eu[3]}, the store {st_eu[1]}) and to stock's 256 on a PADS one (top {st_pads[3]}, "
      f"the store {st_pads[1]})", st_eu[2] == P_COUNT and st_eu[3] == 64 and st_eu[1] == 64 and st_pads[3] == 256 and
      st_pads[1] == 128, (st_eu, st_pads))


def knob_after_leave(mode, eu=True):
    """a sequence's screen (0x1f) shown on the only EUCLID sequence (128 kept), which then leaves EUCLID for `mode` (the
    app's set, FUN_0809fa50: the screen stays open); Step Count's knob, then turned up twice"""
    def f():
        layer_setup(v, count0=128, flag=0)
        if eu:
            v.open_roll(0, 0)
            v.steps(4)
            v.pick(2)
            v.steps(4)
        for at in (0x10, 0x18):
            v.uc.mem_write(APP + at, struct.pack("<IH", 0x080EAF38, 0x100))
        v.tcall(SETSCREEN, APP, 2, 0, 0)
        v.steps(3)
        v.tcall(SETSCREEN, APP, 0x1F, 0, 0)
        v.steps(4)
        v.tcall(APPSET, APP, v.ref(0, 0), P_MODE, mode, 0)
        v.steps(6)
        view = v.e.r32(v.gui + 0x2B4) & 0xFFFFFFFF
        top, c0 = v.e.r32(view + 0xA08 + 0x150), v.get(0, 0, P_COUNT)
        for _ in range(2):
            v.uc.mem_write(SCRATCH + 0x6C0, struct.pack("<HHIHHhHhH", 0x32, 0, TAG_MSG, 0x100, 0, 1, 0, 400, 0)
                           + bytes(12))
            v.tcall(0x080AED32, view, SCRATCH + 0x6C0)
            v.steps(3)
        return v.e.r32(view) & 0xFFFFFFFF, top, c0, v.get(0, 0, P_COUNT), v.get(0, 0, P_MODE)
    return forked(f)


for mode, name in ((1, "KEYS"), (3, "MOD")):
    kl = knob_after_leave(mode)
    check(f"the sequence's screen (0x1f) open while its EUCLID sequence (the only one) leaves for {name}: Step Count's knob "
          f"back to stock's top 256 (top {kl[1]}), 128 turned up twice: 130 as stock ({kl[3]})",
          kl[0] == VT_SEQ and kl[4] == mode and kl[1] == 256 and kl[2] == 128 and kl[3] == 130, kl)
kn = knob_after_leave(1, eu=False)
check(f"... the same on a sequence never EUCLID (stock): top 256, 130 ({kn})", kn[0] == VT_SEQ and kn[1] == 256 and
      kn[3] == 130, kn)


def frame_cost():
    eu_from_pads(v)
    for at in (0x10, 0x18):
        v.uc.mem_write(APP + at, struct.pack("<IH", 0x080EAF38, 0x100))
    v.tcall(SETSCREEN, APP, 0x1F, 0, 0)
    v.steps(4)
    n, inside = [0], [False]
    ent = v.e.sym["eu_knobs"] & ~1
    ret = []

    def hk(uc, a_, sz, d):
        if a_ == ent and not inside[0]:
            inside[0] = True
            ret.append(uc.reg_read(UC_ARM_REG_LR) & ~1)
        if inside[0]:
            if a_ == ret[-1]:
                inside[0] = False
            else:
                n[0] += 1
    h = v.uc.hook_add(UC_HOOK_CODE, hk)
    for _ in range(4):
        assert v.s.gui_frame()
    v.uc.hook_del(h)
    return n[0] / 4


c = forked(frame_cost) if has else 1e9
check(f"cost: eu_knobs {c:.0f} GUI instructions a frame on a EUCLID sequence's screen (ceiling {GUI_KNOB_CEILING}); "
      "called only while a sequence is EUCLID", c <= GUI_KNOB_CEILING, c)

# ====================================================================================== bank 2 erased
w = boot(False)
layer_setup(w, flag=1)
save_load(w)
sw = state(w)
check("bank 2 erased: a sequence with the EUCLID flag and 128 / 100 steps loads and stays 128 / 100 (nothing kept, "
      "nothing capped: stock's PADS)", sw[0][0] == 128 and sw[2][0] == 100 and sw[0][1] == 1 and sw[2][1] == 0,
      {k: sw[k][:2] for k in range(4)})

print(f"{fails} failed")
sys.exit(1 if fails else 0)
