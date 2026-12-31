"""Sequencer edits made live (CYBER2.6 fluidity round: stepmod.c, euclid.c), on the whole firmware (fwrig.Sim: a
real boot, bank 2 live, the audio / disk / GUI tasks; the rigs of test_euclid_e2e.py and test_euclid_live.py).

1. The MOD editor with the transport stopped (stepmod.c roll_tick). Its lane is opaque on both LTDC layers, and the top
   one is drawn by the partial pass, which stock asks for only while the transport runs (roll + 0xa939): 2.5 asked for
   the full pass alone, so after a bar set by touch, a bar lowered after a run, a BR detent or a TL step select the old
   bar / frame / digits stayed on the composed screen (751 / 1,473 / 10 px, never fixed). Each must now show on the next
   GUI frame on the composed screen (test_euclid_e2e.py's model: the top layer over the bottom, its opaque CLUT
   entries), the bottom layer pixel for pixel the base build's, and the edit's frame no dearer than a tap on stock's
   PADS roll in the same rig (it redraws both passes too).
2. The MOD editor while the sequence plays (stepmod.c flush). 2.5 sent the edited layer whole once a frame
   (FUN_080985a0: every layer-0 setting posted, and the engine relaunches a playing sequence on 0xb7 / 0xbe / 0xc0:
   +0x59 / +0x5b and the pattern's base written, the SEQ source back to step 1). Now each changed step goes to the
   engine as one event post (kind 1: add / update by id; kind 2: delete by id), as stock's roll edits send them, at most
   32 a GUI frame (FUN_08051788 waits above 32 pending), the rest on the next frames. A 64-step MOD sequence playing,
   the edit before block K, each case against a run with no edit from the same state: a BR detent, a bar set to 0 by a
   touch (a delete), a drag across all 64 steps (64 updates over 2 frames), a drag erasing all 64 (32 deletes queued, 32
   at once); checked: no setting posted, no "delete every event" (kind 2, id 0), no play-field write the no-edit run
   does not make (no relaunch), the engine's copy == the app's layer at the end, every block's SEQ value
   (stepmod_value) the no-edit run's step number (no restart) and, once its post is in, the new value. The transport
   stopped: the frame still sends the layer whole (stock's path, as 2.5).
3. The mode list picks that leave the stored mode as it is, where EUCLID is involved (euclid.c same_pick): the piano
   roll's popup (EUCLID -> PADS, EUCLID -> EUCLID, PADS -> EUCLID) and the Seq tab's mode row (PADS on a EUCLID
   sequence; the parameter view GUI + 0x164a0 opened by GUI message 0xab). 2.5 handed them to the app's set, which sends
   the 4 layers again and relaunches the playing sequence (the hits due at the pick lost). Now: no setting or event
   posted, no play-field write, every note-on and the audio == a run with no pick and the same GUI steps; the flag and
   the header as picked; the GUI gets the same refreshes as from the app (0x66 a = 1, then the roll's own a = 0) and
   the project is marked changed. Stock's own PADS -> PADS re-pick (both lists) still goes to the app (24 setting posts).
4. Bank 2 erased: a PADS -> PADS pick on the roll and a run: note-ons and audio == the base build's.
Costs (GUI instructions): an idle MOD frame and a MOD frame while the transport runs no more than the base build's; the
frame that shows a stopped MOD edit (both passes now) at most twice the base build's (its full pass alone) and 450,000;
the list's notify for a pick (ceiling, the base build's over it); a MOD edit's messages and the frame hook's sends no
more than the base build's (a single move across 64 steps: at most 25 % more). Audio: nothing here runs in the audio
task (0 instructions a block added).
The base build (f26/tree4): SEQLIVE_DIGESTS=1 prints its digests from this script.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R1

DIGESTS = os.environ.get("SEQLIVE_DIGESTS") == "1"
# the base build's (f26/tree4), this script, 2026-12-25 (SEQLIVE_DIGESTS=1)
BASE = {"mod_idle": 159573, "mod_run": 295238,
        "mod0": "72f020e23c4389d8", "mod1": "c156f053000e4015", "mod2": "e8bb3d81ab229fd6", "mod3": "5bda91f6e55c458c",
        "mod0_frame": 167364, "mod1_frame": 255866, "mod2_frame": 251931, "mod3_frame": 162723,
        "eu_pads": 27747, "eu_eu": 27555, "tab_eu": 5122, "pads_eu": 18575,
        "m_br": 10306, "m_zero": 11048, "m_drag": 77036, "m_erase": 52464,
        "nob2": "c46e6bae66faa0ae92004d90d131fd24e8b366d1"}
# a MOD edit's GUI instructions against the base build's: no more for a detent or a tap; a single move across 64 steps
# (64 posts instead of the layer's 16 settings, a "delete every event" and its events) at most 25 % more
BIG_EDIT = 1.25
FRAME_CEILING = 450_000       # GUI instructions of the frame that shows a stopped MOD edit (both passes)
PICK_CEILING = 20_000         # GUI instructions of the list's notify for a pick that leaves the mode as it is (the roll's
                              # count includes the popup's fill; the base build is over it: the app's set sends the 4
                              # layers again)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   {detail}"))
    sys.stdout.flush()
    if not ok:
        fails += 1


def counted(uc, fn):
    n = [0]
    h = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, d: n.__setitem__(0, n[0] + 1))
    try:
        fn()
    finally:
        uc.hook_del(h)
    return n[0]


class Inside:
    """the GUI task's instructions inside the calls of the function at `entry` (to their return), while armed. A call
    the rig makes itself (tcall) returns to the rig's stop address, which never runs: the rig ends it (direct_done)"""
    live = []

    def __init__(self, v, entry):
        self.v, self.entry, self.ret, self.n, self.on = v, entry & ~1, None, 0, False
        self.h = v.uc.hook_add(UC_HOOK_CODE, self._hook)
        Inside.live.append(self)

    @staticmethod
    def direct_done():
        for x in Inside.live:
            x.ret = None

    def _hook(self, uc_, a, sz, d):
        if not self.on or self.v.s.running != "gui":
            return
        if self.ret is None:
            if a == self.entry:
                self.ret = uc_.reg_read(UC_ARM_REG_LR) & ~1
                self.n += 1
        elif a == self.ret:
            self.ret = None
        else:
            self.n += 1

    def close(self):
        self.v.uc.hook_del(self.h)
        Inside.live.remove(self)


# ====================================================================================== 1. the MOD editor, stopped
src = open("tests/seqs/test_euclid_e2e.py").read()
g1 = {"__name__": "seqlive_e2e", "__file__": __file__}
exec(compile(src[:src.index("def counted(fn, *a):")], "test_euclid_e2e_head", "exec"), g1)
u, screen, layer_box, passes, running, gframe = (g1[k] for k in ("u", "screen", "layer_box", "passes", "running",
                                                                  "gui_frame_"))
fails += g1["fails"]
UNIT = 960


def ran(n=4):
    running[0] = True
    for _ in range(n):
        gframe()
    running[0] = False


def bottom_hash():
    return hashlib.sha1(layer_box[0]).hexdigest()[:16]


def shown_next(tag, edit):
    """the edit, then one GUI frame: (composed == bottom, bottom changed, bottom digest, the frame's GUI instructions)"""
    b0 = layer_box[0]
    passes.clear()
    edit()
    n = counted(u.uc, gframe)
    stale = sum(1 for a, b in zip(screen(), layer_box[0]) if a != b)
    if DIGESTS:
        print(f"  digest {tag}: bottom {bottom_hash()} frame {n} stale {stale} passes {passes}")
    return stale, layer_box[0] != b0, bottom_hash(), n


tap = g1["g"]["tap"]
u.add(0, 0, [])
for s_ in (0, 4, 8, 12):
    u.uc.mem_write(g1["SCRATCH"] + 0x640, tap(0, s_, UNIT, 0))
    u.tcall(0x08063B38, u.store(0, 0) + 0x18, g1["SCRATCH"] + 0x640)
    u.tcall(0x08063C58, u.store(0, 0) + 0x18, g1["APP"] + 0xE808, 0)
u.tcall(0x080985A0, g1["APP"], u.ref(0, 0), 0)
u.steps(2)
u.open_roll(0, 0)
for _ in range(3):
    gframe()
bx = u.box()
ran(4)


def stock_tap():
    x, y = bx[0] + 8 + 6 * (bx[2] - 16) // 16, bx[1] + 6 + 2 * 10
    u.touch(4, x, y)
    u.touch(6, x, y)


st_stale, st_drawn, _, st_frame = shown_next("stock PADS tap", stock_tap)
check(f"control: stock's PADS roll, stopped after a run, a tap shows on the next frame on both layers "
      f"({st_frame:,} GUI instructions)", st_stale == 0 and st_drawn, st_stale)

u.switch(0, 1, 3)
u.add(0, 1, [(k * UNIT, UNIT, 20 + 6 * k) for k in range(16)])
u.open_roll(0, 1)
for _ in range(3):
    gframe()
bx = u.box()
check("the MOD lane is shown (header MOD)", u.e.cstr(u.pv + 0xE230 + 0x65) == "MOD", u.e.cstr(u.pv + 0xE230 + 0x65))
idle = counted(u.uc, gframe)
check(f"an idle MOD frame (nothing changed, stopped): {idle:,} GUI instructions, the base build's "
      f"{BASE.get('mod_idle', 0):,}", DIGESTS or idle <= BASE.get("mod_idle", 0), idle)


def mod_touch(step, frac):
    def f():
        x = bx[0] + 4 + step * (bx[2] - 8) // 16 + 3
        y = bx[1] + 14 + int(frac * (bx[3] - 30))
        u.touch(4, x, y)
        u.touch(6, x, y)
    return f


running[0] = True
run_frame = counted(u.uc, gframe)                    # a frame of this lane while the transport runs: both passes, as
running[0] = False                                   # stock asks for them every frame then (nothing added there)
gframe()
check(f"a MOD frame while the transport runs: {run_frame:,} GUI instructions, the base build's "
      f"{BASE.get('mod_run', 0):,}", DIGESTS or run_frame <= BASE.get("mod_run", 0), run_frame)
if DIGESTS:
    print(f"  digest mod_run: {run_frame}")
cases = (("a bar set by touch (stopped from the open)", mod_touch(3, 0.9), False),
         ("a bar lowered by touch after a run", mod_touch(5, 0.1), True),
         ("BR +1 on the selected step after a run", lambda: u.knob(3, 400), True),
         ("TL +1 (the next step selected) after a run", lambda: u.knob(0, 400), True))
for i, (tag, edit, after_run) in enumerate(cases):
    if after_run:
        ran(4)
    stale, drawn, bh, frame = shown_next(f"mod{i}", edit)
    if DIGESTS:
        print(f"  digest mod{i}_frame: {frame}")
    want = BASE.get(f"mod{i}")
    check(f"MOD lane, transport stopped: {tag}: on the next GUI frame the composed screen == the bottom layer "
          f"({stale} px differ), the bottom layer drawn as the base build draws it; the frame {frame:,} GUI "
          f"instructions (the base build's {BASE.get(f'mod{i}_frame', 0):,}: its full pass alone), at most twice the "
          f"base build's and {FRAME_CEILING:,}",
          stale == 0 and drawn and (DIGESTS or (bh == want and frame <= min(2 * BASE.get(f"mod{i}_frame", 0), FRAME_CEILING))),
          (stale, drawn, bh, want, frame))

# ====================================================================================== 2. and 3. playing
src = open("tests/seqs/test_euclid_live.py").read()
g = {"__name__": "seqlive_live", "__file__": __file__}
exec(compile(src[:src.index("# ====================================================================================== bank 2 live")],
             "test_euclid_live_head", "exec"), g)
boot, Rec, hooks, forked, play, install, old_events, engine_list = (g[k] for k in (
    "boot", "Rec", "hooks", "forked", "play", "install", "old_events", "engine_list"))
K, TOTAL, APP, SCRATCH = g["K"], g["TOTAL"], g["APP"], g["SCRATCH"]
fails += g["fails"]
TAG_MSG, GUI_POST, SETSCREEN = 0x080CFBA4, 0x080B5758, 0x0809EAEC


def gui_posts(v, log):
    def f(uc_, a, sz, d):
        m = bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R1), 0x18))
        kind, cell, a_ = struct.unpack_from("<H", m)[0], struct.unpack_from("<H", m, 8)[0], struct.unpack_from("<i", m, 12)[0]
        log.append((kind, cell, a_))
    return v.uc.hook_add(UC_HOOK_CODE, f, begin=GUI_POST, end=GUI_POST)


def mrun(v, rec, edit=None, ctrl_steps=0, seqv=False, cost=()):
    """the shown cell playing from the pattern's start, TOTAL blocks; the edit (or ctrl_steps GUI steps) before block K.
    cost: functions whose GUI instructions count from the edit to 3 frames after it (out["gui"])"""
    rec.posts.clear(), rec.sets.clear()
    v.steps(2)
    play(v)
    rec.on = True
    h = hashlib.sha1()
    out = {"seqv": [], "pf": [], "gposts": [], "gui": 0}
    ins = [Inside(v, a) for a in cost]
    for b in range(TOTAL):
        if b == K:
            rec.posts.clear(), rec.sets.clear()
            for x in ins:
                x.on = True
            if edit:
                hk = gui_posts(v, out["gposts"])
                edit(v)
                Inside.direct_done()
                v.uc.hook_del(hk)
            elif ctrl_steps:
                v.steps(ctrl_steps)
            out["at_edit"] = len(rec.posts)
        assert v.s.audio_block(), v.s.b.crashes
        h.update(v.s.out())
        if seqv:
            out["seqv"].append(v.s.call(v.e.sym["stepmod_value"], 1)[1] & 0xFFFFFFFF)
        assert v.s.disk_step()
        if b % 4 == 0:
            n0 = len(rec.posts)
            assert v.s.gui_frame()
            out["pf"].append((b, len(rec.posts) - n0))
            if b == K + 8:
                for x in ins:
                    x.on = False
        rec.blk += 1
    out["gui"] = sum(x.n for x in ins)
    for x in ins:
        x.close()
    rec.on = False
    out.update(notes=list(rec.notes), writes=list(rec.writes), audio=h.hexdigest(), posts=list(rec.posts),
               sets=list(rec.sets), eng=engine_list(v), app=v.raw(0, 0), flag=v.flag(0, 0),
               hdr=v.e.cstr(v.pv + 0xE230 + 0x65), dirty=v.e.r8(APP + 0x8CC4))
    return out


def extra_writes(E, A):
    return [w for w in E["writes"] if w[0] >= K and w not in [x for x in A["writes"] if x[0] >= K]]


v = boot(True)
rec = Rec()
hooks(v, rec)
TAB = v.gui + 0x164A0


def tab_pick(value):
    def f(v_):
        v_.uc.mem_write(SCRATCH + 0x6E0, struct.pack("<HHIHHIII", 0x3C, 0, TAG_MSG, 0, 0, value, 0xB7, 0) + bytes(8))
        v_.tcall(v_.vslot(TAB, 12), TAB, SCRATCH + 0x6E0)
        Inside.direct_done()
        v_.steps(12)
    return f


def roll_pick(i):
    def f(v_):
        v_.pick(i)
    return f


def pick_case(key, tag, edit, A, flag, hdr, refresh, notify):
    E = forked(lambda: mrun(v, rec, edit=edit, cost=(notify,)))
    mine = [p for p in E["gposts"] if p[1] == 0x100][:len(refresh)]
    if DIGESTS:
        print(f"  digest {key}: notify {E['gui']} gposts {E['gposts']}")
    ok = (not E["sets"] and not E["posts"] and not extra_writes(E, A) and E["notes"] == A["notes"] and
          E["audio"] == A["audio"] and E["flag"] == flag and E["hdr"] == hdr and E["dirty"] == 1 and mine == refresh
          and (DIGESTS or E["gui"] <= min(PICK_CEILING, BASE.get(key, 0) - 1)))
    check(f"{tag} while the sequence plays: nothing reaches the engine (no setting / event post, no relaunch write), "
          f"every note-on and the audio == the run with no pick and the same GUI steps; flag {flag}, header {hdr}; the "
          f"sequence's refreshes {refresh} as the app's set posts them, the project marked changed; the list's notify "
          f"{E['gui']:,} GUI instructions (the base build's {BASE.get(key, 0):,})",
          ok, (len(E["sets"]), len(E["posts"]), extra_writes(E, A)[:3], E["notes"] == A["notes"], E["audio"] == A["audio"],
               E["flag"], E["hdr"], E["dirty"], mine, E["gui"]))


install(v, old_events(1), 1)                         # a EUCLID sequence (cell 1, the flag 1) with steps
v.open_roll(0, 0)
v.steps(4)
check("a EUCLID sequence on the roll (header EUCLID, flag 1)", v.e.cstr(v.pv + 0xE230 + 0x65) == "EUCLID" and
      v.flag(0, 0) == 1)
A12 = forked(lambda: mrun(v, rec, ctrl_steps=12))
ROLL_REFRESH = [(0x66, 0x100, 1), (0x66, 0x100, 0)]  # the app's (a = 1: the roll laid out again), then the roll's own
pick_case("eu_pads", "the roll's list: EUCLID -> PADS", roll_pick(0), A12, 0, "PADS", ROLL_REFRESH, v.vslot(v.pv, 12))
pick_case("eu_eu", "the roll's list: EUCLID -> EUCLID", roll_pick(2), A12, 1, "EUCLID", ROLL_REFRESH, v.vslot(v.pv, 12))
v.uc.mem_write(SCRATCH + 0x700, struct.pack("<HHIHHIII", 0xAB, 0, TAG_MSG, 0x100, 0, 0, 0, 0))
v.s.call(GUI_POST, APP + 0x30, SCRATCH + 0x700)      # the sequence's parameter view (its Seq tab), as stock opens it
v.steps(6)
check("the Seq tab: the parameter view shows sequence 1 (cell 0x100), its notify ours, every other slot of its table "
      "the flash table's (0x080f00c4)",
      v.e.r16(TAB + 0x12AC) == 0x100 and v.vslot(TAB, 12) == v.e.sym.get("eu_tab_notify", 0) | 1 and
      all(v.vslot(TAB, i) == v.e.r32(0x080F00C4 + 4 * i) & 0xFFFFFFFF for i in range(16) if i != 12),
      (hex(v.e.r16(TAB + 0x12AC)), hex(v.vslot(TAB, 12))))
A12 = forked(lambda: mrun(v, rec, ctrl_steps=12))
pick_case("tab_eu", "the Seq tab's mode row: PADS on a EUCLID sequence", tab_pick(0), A12, 1, "EUCLID",
          [(0x66, 0x100, 1)], v.vslot(TAB, 12))
v.setflag(0, 0, 0)
v.steps(2)
A12 = forked(lambda: mrun(v, rec, ctrl_steps=12))
E = forked(lambda: mrun(v, rec, edit=tab_pick(0)))
check("the Seq tab's mode row: stock's PADS -> PADS still goes to the app's set (its 4 layers sent again: 24 setting "
      "posts)", len(E["sets"]) == 24 and E["flag"] == 0, (len(E["sets"]), E["flag"]))
v.open_roll(0, 0)
v.steps(4)
A12 = forked(lambda: mrun(v, rec, ctrl_steps=12))
pick_case("pads_eu", "the roll's list: PADS -> EUCLID", roll_pick(2), A12, 1, "EUCLID", ROLL_REFRESH, v.vslot(v.pv, 12))
E = forked(lambda: mrun(v, rec, edit=roll_pick(0)))
check("the roll's list: stock's PADS -> PADS still goes to the app's set (24 setting posts)",
      len(E["sets"]) == 24 and E["flag"] == 0 and E["hdr"] == "PADS", (len(E["sets"]), E["flag"], E["hdr"]))

# ---- MOD, playing: a 64-step MOD sequence on cell (0, 0)
N = 64
v.switch(0, 0, 3)
v.s.setting(v.store(0, 0), 0x86, N)
v.tcall(0x080985A0, APP, v.ref(0, 0), 0)
v.add(0, 0, [(k * UNIT, UNIT, 20 + k % 50) for k in range(N)])
v.open_roll(0, 0)
v.steps(4)
check(f"a {N}-step MOD sequence on the roll (header MOD)", v.e.cstr(v.pv + 0xE230 + 0x65) == "MOD" and
      v.get(0, 0, 0x86) == N, (v.e.cstr(v.pv + 0xE230 + 0x65), v.get(0, 0, 0x86)))
mbx = v.box()


def values(app):
    out = {}
    for ev in app:
        start, pitch = struct.unpack_from("<I", ev, 4)[0], struct.unpack_from("<H", ev, 0x10)[0]
        out.setdefault(start // UNIT, min(pitch, 127))
    return out


def ev_posts(E):
    """(kind, id) of each event post: kind 1 add / update, kind 2 delete"""
    return [(p[0x18], struct.unpack_from("<I", p, 0x0C)[0]) for p in E["posts"]]


A = forked(lambda: mrun(v, rec, seqv=True))
app0 = values(A["app"])
MOD_COST = (v.vslot(v.pv, 13), v.vslot(v.roll, 4), v.vslot(v.roll, 5), v.vslot(v.roll, 6), v.e.sym["stepmod_frame"])


def mod_case(key, tag, edit, n_posts, kinds, frame_cap=32, big=False):
    E = forked(lambda: mrun(v, rec, edit=edit, seqv=True, cost=MOD_COST))
    if DIGESTS:
        print(f"  digest {key}: gui {E['gui']}")
    vals = values(E["app"])
    posts = ev_posts(E)
    # every block's SEQ value: the no-edit run's step number; its value the no-edit run's up to the edit, the new value
    # once the GUI frame that posted it has run (a step not changed: the no-edit run's)
    last = max([b for b, n in E["pf"] if n] or [K])
    bad = []
    for b, (x, y) in enumerate(zip(E["seqv"], A["seqv"])):
        if (x >> 8) != (y >> 8):
            bad.append((b, "step", hex(x), hex(y)))
        elif b < K and x != y:
            bad.append((b, "before", hex(x), hex(y)))
        elif b > last and (x & 0xFF) != vals.get((x >> 8) % N, 0):
            bad.append((b, "value", hex(x), vals.get((x >> 8) % N, 0)))
    per_frame = [n for _, n in E["pf"]]
    ok = (not E["sets"] and len(posts) == n_posts and {k_ for k_, _ in posts} <= kinds and (2, 0) not in posts and
          not extra_writes(E, A) and E["eng"] == E["app"] and not bad and max(per_frame) <= frame_cap and
          (DIGESTS or E["gui"] <= BASE.get(key, 0) * (BIG_EDIT if big else 1)))
    check(f"MOD playing: {tag}: no setting posted, {len(posts)} event posts (kinds {sorted({k_ for k_, _ in posts})}), "
          f"at most {max(per_frame)} a GUI frame, no relaunch write, the engine's copy == the app's layer, every "
          f"block's SEQ value the no-edit run's step and the new value once posted; the edit's messages and the frame "
          f"hook's sends {E['gui']:,} GUI instructions (the base build's {BASE.get(key, 0):,})",
          ok, (len(E["sets"]), len(posts), posts[:4], extra_writes(E, A)[:3], E["eng"] == E["app"], bad[:4], per_frame,
               E["gui"]))
    return E, vals


E, vals = mod_case("m_br", "BR +1 on the selected step", lambda v_: v_.knob(3, 400), 1, {1})
check("...the step's value is the old one + 1, every other step's unchanged",
      vals == {**app0, 0: app0[0] + 1}, (vals.get(0), app0.get(0)))


CW = max(1, (mbx[2] - 4) // N)                       # stepmod.c geo_of: a step's width, the lane's left edge
GX = mbx[0] + (mbx[2] - CW * N) // 2


def touch_zero(v_):                                  # step 6 down to the lane's floor: value 0, the event removed
    x = GX + 6 * CW + CW // 2
    v_.touch(4, x, mbx[1] + 2)
    v_.touch(6, x, mbx[1] + 2)


E, vals = mod_case("m_zero", "a bar set to 0 by a touch (its event removed)", touch_zero, 1, {2})
check("...step 6 has no event any more, every other step unchanged", 6 not in vals and
      all(vals.get(k) == app0[k] for k in app0 if k != 6), sorted(set(app0) - set(vals)))


def drag(y_frac):
    def f(v_):
        y = mbx[1] + 13 + int(y_frac * (mbx[3] - 26))
        v_.touch(4, mbx[0] + 3, y)
        v_.touch(5, mbx[0] + mbx[2] - 3, y)          # one move across every step
        v_.touch(6, mbx[0] + mbx[2] - 3, y)
    return f


E, vals = mod_case("m_drag", f"a drag across all {N} steps at one height (in one move)", drag(0.75), N, {1}, big=True)
check(f"...every step at the drag's value", len(set(vals.values())) == 1 and len(vals) == N, sorted(set(vals.values())))


def erase(v_):
    y = mbx[1] + 2
    v_.touch(4, mbx[0] + 3, y)
    v_.touch(5, mbx[0] + mbx[2] - 3, y)
    v_.touch(6, mbx[0] + mbx[2] - 3, y)


E, vals = mod_case("m_erase", f"a drag erasing all {N} steps in one move (32 deletes queued, the rest posted at once)",
                   erase, N, {2}, frame_cap=N, big=True)
check("...no event left", vals == {}, len(vals))

# ---- the transport stopped: the frame sends the layer whole (stock's path), and it then plays the edit


def stopped():
    v.knob(3, 400)
    v.steps(2)
    return dict(sets=len(rec.sets), eng=engine_list(v), app=v.raw(0, 0))


rec.posts.clear(), rec.sets.clear()
S = forked(stopped)
check("MOD, transport stopped: a BR detent's frame sends the layer whole as stock's edits do (16 setting posts), the "
      "engine's copy == the app's layer", S["sets"] == 16 and S["eng"] == S["app"], (S["sets"], S["eng"] == S["app"]))

# ====================================================================================== 4. bank 2 erased
w = boot(False)
recw = Rec()
hooks(w, recw)
install(w, old_events(1), 1)
w.open_roll(0, 0)
w.steps(4)
Ew = forked(lambda: mrun(w, recw, edit=roll_pick(0)))
dw = hashlib.sha1(repr((Ew["notes"], Ew["audio"], len(Ew["sets"]))).encode()).hexdigest()
if DIGESTS:
    print(f"  digest nob2: {dw}")
check("bank 2 erased: the roll's list is stock's, a PADS pick on the sequence (the flag left in its store) and the run: "
      "note-ons, audio and setting posts == the base build's", DIGESTS or dw == BASE.get("nob2"), dw)
if DIGESTS:
    print(f"  digest mod_idle: {idle}")
print(f"{fails} failed" if fails else "all passed")
sys.exit(1 if fails else 0)
