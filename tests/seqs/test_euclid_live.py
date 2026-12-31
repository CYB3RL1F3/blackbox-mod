"""EUCLID edited while the sequence plays (2.6: euclid.c), on the whole firmware (fwrig.Sim: a real boot, bank 2
live, a project load with 16 sample pads, the audio / disk / GUI tasks; test_euclid.py's EU rig). FPSCR FZ + DN from
reset on, as the unit runs.

The report (CYBER2.5, the unit): turning a EUCLID knob while the sequence plays stops the sound, then it restarts. The
cause: every EUCLID edit sent the whole layer again (FUN_080985a0), which posts every layer-0 setting to the engine; its
setting switch (@0x0805ebda) acts on 0xbe (the play state: +0x5b = 1, then the relaunch FUN_0805cb64), 0xc0
(FUN_0805e364: the pattern's base) and 0xb7 (+0x59 / +0x5f) even when the value is the same, and the sequence relaunches.
Stock's PADS roll edits post only the changed event (an add FUN_08097f1c -> FUN_0804c798, a delete @0x08098110 ->
FUN_0804c7e8) and the sequence plays on. The fix posts each change the same way.

One boot and load, then every case from the same state (a fork per case, so each starts bit for bit the same): a EUCLID
sequence (cell 1, the flag 1, pads 1 / 2 / 3 with steps) playing on its grid, as test_euclid.py / test_seqcost.py set it
playing; the edit at block K while pad 1's step-5 note sounds. Each control: TR up / down / three detents in one turn,
BL up / two down, a tap on a dot (on, and off on the sounding step), the panel's "Step N" line; each with Step Mode off
(Step Len 1/16) and on (the default: the engine stretches, +0x5e). Checked per case:
- the engine gets exactly the edit: no setting posted (FUN_08051738), no "delete every event" (kind 2, id 0), and the
  posts replayed on the layer as it was (stock's list rules) give the layer as the app now holds it; the engine's own copy
  == the app's layer, every byte, in order;
- up to the edit, every note-on, routed message and play-field write == the run with no edit; the notes sounding at the
  edit end as with no edit, or, where their pad's next note starts first, exactly as the engine ends a note at its pad's
  next one in a run with both and no edit (no cut, no all-notes-off); no message reaches the sequence or 0x400 from the
  edit on but a run with the new pattern from the start; the play fields (+0x30, +0x58, +0x5c, +0x60, +0xc20, the
  pattern's base) are written exactly as in that run (no relaunch, no reposition);
- Step Mode off: from the edit on, every note-on (FUN_0805cef4, every argument, in order) and pad note == that run's;
- Step Mode on: seqfix.c leaves the play index of a stretched sequence to stock's list rules (an insert at or before it
  moves it on), as on a stock roll edit: the engine's index after the posts == those rules', this pass the note-ons are
  that run's but the steps that landed between the playhead and its next note (they play from the next pass), and from
  the loop's wrap every note-on and pad note == that run's;
- the post order, as a stock roll user's taps send it: one TR detent or a tap posts every removal, then every add in
  step order; BL posts each moved event once, as it now is;
- TL and BR: nothing posted, the run == the run with no edit, audio included.
Another cell and pattern: sequence 15 (row 3, column 2) on pattern C (layer 2), Step Mode off, for TR (one detent,
three), BL and a tap: every post goes to that cell's engine id and that layer, the engine's copy == the layer, every
other engine list (16 sequences x 4 patterns) unchanged, from the edit on every note-on == the run with the new pattern
from the start; a moved event of id 0 sends the layer whole (an update by id 0 would empty the engine's layer).
Also: the transport stopped (edits, then play: audio and note-ons == the pattern loaded; the layer and the project's
saved file, after the Save's copy of the live project FUN_08090704, == the base build's); no edit: audio and note-ons ==
the base build's; bank 2 erased: the EUCLID sequence plays, a knob turn on its roll is stock's, audio, note-ons and the
layer == the base build's; costs: the GUI instructions of the edits and the audio instructions an edit adds to the
block that applies it (ceilings the base build is over), a TL / BR detent no more GUI instructions than the base's.
The base build: 2.5 + the ratchet editor (EULIVE_DIGESTS=1 prints its digests from this script).
NOT run: the unit's real transport (the play state is set as every sequencer suite sets it), the M7's timing.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import gc
import hashlib
import os
import pickle
import re
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

import fwrig

# the base build's (2.5 + the ratchet editor), this script, 2026-12-24: EULIVE_DIGESTS=1 prints them
BASE = {"noedit": "a70080997c8bbf3b8aacb9b0e9f9f79c9097aef6", "stopped": "0569b8df03a93dce85f3402c6e4bd63bc524792c",
        "nob2": "66a1fe1708260977a778c371069cbdffd95f0a00"}
BASE_TLBR = {"TL": 685, "BR": 689}   # the base build's GUI instructions of a TL / a BR detent (nothing edited), this script
DIGESTS = os.environ.get("EULIVE_DIGESTS") == "1"
TR_GUI = 16_000          # GUI instructions of one TR detent (the knob message): 14,517 here, the base 17,557
GUI_CEILING = 60_000     # ... of any edit here: 37,878 here (TR, three detents), the base 162,022
AUDIO_CEILING = 12_000   # audio-task instructions an edit adds to the block that applies it: 8,844 here, the base 14,314+
FZ_DN = 0x03000000
_boot = fwrig.Boot.boot


def _boot_fzdn(self):                                  # set before the reset handler runs: every task inherits it
    self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | FZ_DN)
    return _boot(self)


fwrig.Boot.boot = _boot_fzdn
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   {detail}"))
    sys.stdout.flush()
    if not ok:
        fails += 1


have = os.path.exists("src/seqs/euclid.c")
check("EUCLID is in this tree (src/seqs/euclid.c)", have)
if not have:
    sys.exit(1)

# test_euclid.py's rig (it runs test_stepmod.py's Unit), as test_euclid_e2e.py takes it
src = open("tests/seqs/test_euclid.py").read()
g = {"__name__": "eu_live_rig", "__file__": __file__}
exec(compile(src[:src.index("# ====================================================================================== 1. the engine")],
             "test_euclid_head", "exec"), g)
exec(compile(src[src.index("# ====================================================================================== the Unit rig"):
                 src.index("# ====================================================================================== 2. bank 2 live")],
             "test_euclid_rig", "exec"), g)
EU, SCRATCH, APP = g["EU"], g["SCRATCH"], g["APP"]
P_EU, P_STEPMODE, P_LAYER = 0x195, 0x88, 0xC0
NOTE_ON, ROUTER, POST_SET, POST_EV = 0x0805CEF4, 0x0805F460, 0x08051738, 0x08051788
SYNC, LIST_SET, LIST_CLEAR, STORE_SET = 0x080985A0, 0x08063B38, 0x08063CC0, 0x08093ECC
ENGINE = 0x24037038
K, TOTAL = 20, 64                                     # the edit before block K; blocks in a run
PLAY_FIELDS = ((0x30, 4), (0x58, 4), (0x5C, 1), (0x60, 1), (0xC20, 4))   # + the shown pattern's base (pat + 0x38)
OLD = [(0, (0, 4, 8, 12)), (1, (2, 6, 10, 14)), (2, (0, 3, 6, 9, 12))]
UNITS = {1: 960, 0: 240}                              # Step Mode on: 960 a step (the engine stretches); off: Step Len 1/16


def ev(pad, step, ident, unit):
    return struct.pack("<BBHIIIHHI", 1, 0, 0x100 | pad, step * unit, unit, ident, 0, 0, 0)


def old_events(sm):
    return [ev(p, st, 0x5000 + 16 * p + st, UNITS[sm]) for p, steps in OLD for st in steps]


def boot(b2live, row=0, col=0):
    """booted, a project of 16 sample pads loaded, the sequence on cell (row, col) enabled; v.q its engine object,
    v.seqs every sequence's (cell id -> engine object); the shown pattern layer v.layer (0 until a case sets it)"""
    files = {f"h{k}.wav": fwrig.wav16(12000, seed=10 + k) for k in range(16)}
    s = fwrig.Sim(fwrig.IMAGE, b2live, files)
    assert s.ok, s.b.crashes
    s.settle(5)
    x = s.save_project()[2].decode()
    for k in range(16):
        r, c = k // 4, k % 4
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ', x)
        x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\h{k}.wav" '
                                  f'type="sample">\n{m.group(1)}<params ')
    cell = f'<cell row="{row}" column="{col}" layer="1" seqsublayer="0" type="noteseq">'
    m = re.search(re.escape(cell) + r'(\s*<params [^\n]*/>)', x)
    x = x.replace(m.group(0), cell + m.group(1).replace('seqplayenable="0"', 'seqplayenable="1"'))
    x = re.sub(r'globtempo="\d+"', 'globtempo="1200"', x)
    assert s.request_load(x.encode())[0]
    for _ in range(80):
        assert s.step(gui=True), s.b.crashes
    v = EU.__new__(EU)
    v.s, v.e, v.uc = s, s.e, s.uc
    v.gui = v.e.r32(0x24002E6C) & 0xFFFFFFFF
    v.pv, v.roll = v.gui + 0x45E40, v.gui + 0x45E40 + 0x38
    v.scenes, v.hit = [], None
    v.rc, v.layer, v.cell, v.seqs = (row, col), 0, 0x10000 | row << 8 | col, {}
    if b2live:
        v.uc.hook_add(UC_HOOK_CODE, v._hit_hook, begin=v.e.sym["eu_hit"] & ~1, end=v.e.sym["eu_hit"] & ~1)
    mem = bytes(v.uc.mem_read(0xC0000000, 0x2000000))
    i, w = 0, struct.pack("<I", 0x080D0744)
    while (i := mem.find(w, i)) >= 0:
        cid = struct.unpack_from("<I", mem, i + 0x18)[0]
        if i % 4 == 0 and cid & ~0x0303 == 0x10000:   # a sequence: 0x10000 | row << 8 | col
            v.seqs[cid] = 0xC0000000 + i
        i += 4
    v.q = v.seqs[v.cell]
    return v


def lane(v):
    return v.rc[0], v.rc[1], v.layer


def pat(v, q=None, layer=None):
    """an engine sequence's pattern (layer 0..3: +0x320, 0x48 each); the shown one by default"""
    return (v.q if q is None else q) + 0x320 + 0x48 * (v.layer if layer is None else layer)


def install(v, events, sm):
    """the shown layer = these events (in this order, stock's insert), Step Mode sm, the flag 1 (both layer-0
    settings), the pattern layer chosen (0xC0) when not 0, sent to the engine as a load sends it"""
    r, c, layer = lane(v)
    st0, st = v.store(r, c), v.store(r, c, layer)
    v.tcall(LIST_CLEAR, st + 0x18)
    for b in events:
        v.uc.mem_write(SCRATCH + 0x640, b)
        v.tcall(LIST_SET, st + 0x18, SCRATCH + 0x640)
    v.tcall(STORE_SET, st0, P_STEPMODE, sm)
    v.tcall(STORE_SET, st0, P_EU, 1)
    if layer:
        v.tcall(STORE_SET, st0, P_LAYER, layer)
    v.tcall(SYNC, APP, v.ref(r, c), 0)
    if layer:
        v.tcall(SYNC, APP, v.ref(r, c), layer)
    v.steps(2)


def engine_list(v, q=None, layer=None):
    lst = pat(v, q, layer) + 0xC
    n = v.e.r32(lst + 4) & 0xFFFFFFFF
    if not n:
        return []
    pool = v.e.r32(v.e.r32(lst + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
    return [bytes(v.uc.mem_read(pool + 0x18 * (v.e.r16((v.e.r32(lst) & 0xFFFFFFFF) + 2 * k) & 0x3FFF), 0x18))
            for k in range(n)]


def other_lists(v):
    """every other engine list: each sequence's four patterns but the shown one (a post to a wrong cell or layer lands
    in one of them)"""
    return {(cid, layer): hashlib.sha1(b"".join(engine_list(v, q, layer))).hexdigest()
            for cid, q in sorted(v.seqs.items()) for layer in range(4) if (cid, layer) != (v.cell, v.layer)}


def play_index(v):
    return v.e.r32(pat(v) + 0xC + 8)


class Rec:
    def __init__(self):
        self.on = False
        self.blk = 0
        self.notes, self.pads, self.posts, self.sets, self.writes, self.idx = [], [], [], [], [], {}


def hooks(v, rec):
    uc, e = v.uc, v.e

    def on_note(uc_, a, sz, d):
        if rec.on:
            sp = uc_.reg_read(UC_ARM_REG_SP)
            rec.notes.append((rec.blk, uc_.reg_read(UC_ARM_REG_R1), uc_.reg_read(UC_ARM_REG_R2),
                              uc_.reg_read(UC_ARM_REG_R3), e.r32(sp) & 0xFFFFFFFF, e.r32(sp + 4) & 0xFFFFFFFF))

    def on_pad(uc_, a, sz, d):
        if rec.on:
            rec.pads.append((rec.blk, uc_.reg_read(UC_ARM_REG_R2), bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R1), 16))))

    def on_ev(uc_, a, sz, d):
        rec.posts.append(bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R1), 0x30)))

    def on_set(uc_, a, sz, d):
        rec.sets.append(bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R1), 0x18)))

    def on_w(uc_, acc, addr, size, value, _):
        if rec.on:
            rec.writes.append((rec.blk, addr - v.q, size, value & ((1 << (8 * size)) - 1)))

    def on_play(uc_, a, sz, d):                      # seq_play's entry: the edit's posts are in, nothing played yet
        if rec.on and uc_.reg_read(UC_ARM_REG_R0) == v.q and rec.blk not in rec.idx:
            rec.idx[rec.blk] = play_index(v)
    uc.hook_add(UC_HOOK_CODE, on_note, begin=NOTE_ON, end=NOTE_ON)
    uc.hook_add(UC_HOOK_CODE, on_pad, begin=ROUTER, end=ROUTER)
    uc.hook_add(UC_HOOK_CODE, on_ev, begin=POST_EV, end=POST_EV)
    uc.hook_add(UC_HOOK_CODE, on_set, begin=POST_SET, end=POST_SET)
    sp_ = e.sym["seq_play"] & ~1
    uc.hook_add(UC_HOOK_CODE, on_play, begin=sp_, end=sp_)
    for off, n in PLAY_FIELDS + ((pat(v) - v.q + 0x38, 8),):
        uc.hook_add(UC_HOOK_MEM_WRITE, on_w, begin=v.q + off, end=v.q + off + n - 1)


def play(v):
    """playing from the pattern's start, as the sequencer suites set it (test_euclid.py SOUND)"""
    q = v.q
    v.uc.mem_write(q + 0x58, b"\1")
    v.uc.mem_write(q + 0x30, b"\1")
    v.uc.mem_write(q + 0x60, b"\0")
    v.uc.mem_write(q + 0xC20, struct.pack("<I", pat(v)))
    assert v.s.audio_block()
    now = struct.unpack("<q", v.uc.mem_read(ENGINE, 8))[0]
    v.s.call(0x08069C94, 0x24063F00, ENGINE, now & 0xFFFFFFFF, now >> 32, on="audio")
    t = struct.unpack("<q", v.uc.mem_read(0x24063F00, 8))[0]
    v.uc.mem_write(pat(v) + 0x38, struct.pack("<q", t - 10))
    v.uc.mem_write(pat(v) + 0x14, b"\0\0\0\0")


def counted(v, fn):
    n = [0]
    h = v.uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, d: n.__setitem__(0, n[0] + 1))
    try:
        fn()
    finally:
        v.uc.hook_del(h)
    return n[0]


def run(v, rec, events, sm=1, edit=None, playing=True, stopped_edit=None, others_too=False, prep=None):
    """one case from the shared state: the layer installed (then prep(v), if any), playing, TOTAL blocks; the edit (if
    any) before block K (others_too: every other engine list compared from just before the edit to the run's end)"""
    install(v, events, sm)
    if prep:
        prep(v)
    out, others = {}, None
    rec.posts.clear(), rec.sets.clear()
    if stopped_edit:                                  # the transport stopped: the edits, then the same steps as any run
        stopped_edit(v)
    v.steps(2)
    if stopped_edit:
        out["stopped_posts"], out["stopped_sets"] = list(rec.posts), list(rec.sets)
        out["app_after"], out["eng_after"] = v.raw(*lane(v)), engine_list(v)
    if playing:
        play(v)
    rec.on = True
    h = hashlib.sha1()
    for b in range(TOTAL):
        if b == K and edit:
            out["app_before"], out["idx_before"] = v.raw(*lane(v)), play_index(v)
            others = other_lists(v) if others_too else None
            out["rel"] = struct.unpack("<q", v.uc.mem_read(0x38800710, 8))[0] - \
                struct.unpack("<q", v.uc.mem_read(pat(v) + 0x38, 8))[0]
            rec.posts.clear(), rec.sets.clear()
            blocks = v.s.blocks
            out["gui_ins"] = counted(v, lambda: edit(v))
            out["blocks_in_edit"] = v.s.blocks - blocks
            out["posts"], out["sets"] = list(rec.posts), list(rec.sets)
            out["app_after"] = v.raw(*lane(v))
        if b == K:
            out["audio_ins"] = counted(v, lambda: v.s.audio_block())
        else:
            assert v.s.audio_block(), v.s.b.crashes
        h.update(v.s.out())
        assert v.s.disk_step()
        if b % 4 == 0:
            assert v.s.gui_frame()
        rec.blk += 1
    rec.on = False
    out.update(notes=rec.notes, pads=rec.pads, writes=rec.writes, audio=h.hexdigest(), app_end=v.raw(*lane(v)),
               eng_end=engine_list(v), idx=dict(rec.idx))
    if others is not None:
        out["others_same"] = other_lists(v) == others
    return out


def forked(fn):
    """fn() in a child process from this exact state; its result back"""
    sys.stdout.flush()
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r)
        try:
            res = ("ok", fn())
        except BaseException as ex:            # noqa: BLE001
            import traceback
            res = ("error", traceback.format_exc() + repr(ex))
        data = pickle.dumps(res)
        with os.fdopen(w, "wb") as f:
            f.write(data)
        os._exit(0)
    os.close(w)
    with os.fdopen(r, "rb") as f:
        data = f.read()
    os.waitpid(pid, 0)
    st, res = pickle.loads(data)
    assert st == "ok", res
    return res


def knob(k, counts):
    return lambda v: v.knob(k, counts)


def tap(hit):
    def f(v):
        v.hit = hit
        v.touch(4, 100, 100)
        v.touch(6, 100, 100)
        v.hit = None
    return f


# ---- the stock list rules, as the engine applies a post (FUN_08063b38 / FUN_080638ac / FUN_08063938), with the play
# index as those calls keep it (an insert at or before it moves it on, a delete before it moves it back)
def start_of(b):
    return struct.unpack_from("<I", b, 4)[0]


def id_of(b):
    return struct.unpack_from("<I", b, 0xC)[0]


def replay(lst, posts, idx=0):
    lst = list(lst)

    def insert(b):
        nonlocal idx
        if len(lst) + 1 > 511:
            return
        i = len(lst)
        while i and start_of(lst[i - 1]) > start_of(b):
            i -= 1
        lst.insert(i, b)
        if i <= idx:
            idx += 1

    def delete(j):
        nonlocal idx
        del lst[j]
        if j < idx:
            idx -= 1
    for p in posts:
        kind, body = p[0x18], p[:0x18]
        if kind == 2:
            if id_of(body) == 0:
                lst[:], idx = [], 0
                continue
            for j, x in enumerate(lst):
                if id_of(x) == id_of(body):
                    delete(j)
                    break
        elif kind == 1:
            for j, x in enumerate(lst):
                if id_of(x) == id_of(body):
                    if start_of(x) == start_of(body):
                        lst[j] = body
                    elif id_of(body) == 0:
                        lst[:], idx = [], 0
                        insert(body)
                    else:
                        delete(j)
                        insert(body)
                    break
            else:
                insert(body)
    return lst, idx


# ---- the routed messages: pad notes (0x11 on / 0x12 off to a pad, by target), their copies to 0x400, the rest
def notes_of(pads):
    return [x for x in pads if x[1] < 0x400 and x[2][0] in (0x11, 0x12)]


def copies_of(pads):
    return [x for x in pads if x[1] == 0x400 and x[2][0] in (0x11, 0x12)]


def others_of(pads):
    return [x for x in pads if not (x[1] <= 0x400 and x[2][0] in (0x11, 0x12))]


def open_at(pads, k):
    """the pads with a note sounding at block k's start"""
    o = {}
    for blk, tgt, m in notes_of(pads):
        if blk >= k:
            break
        o[tgt] = o.get(tgt, 0) + (1 if m[0] == 0x11 else -1)
    return sorted(t for t, n in o.items() if n > 0)


def first(pads, tgt, typ, k):
    for blk, t, m in notes_of(pads):
        if blk >= k and t == tgt and m[0] == typ:
            return blk, struct.unpack_from("<I", m, 4)[0]
    return None


def split(pads, k):
    """pad notes at blocks >= k: note-offs of notes begun before k (by target), and everything else"""
    open_, early_off, rest = {}, [], []
    for blk, tgt, m in notes_of(pads):
        t = m[0]
        if t == 0x11:
            open_.setdefault(tgt, []).append(blk)
        if blk >= k:
            if t == 0x12 and open_.get(tgt) and open_[tgt][0] < k:
                early_off.append((blk, tgt, m))
            else:
                rest.append((blk, tgt, m))
        if t == 0x12 and open_.get(tgt):
            open_[tgt].pop(0)
    return early_off, rest


def by_block(msgs):
    d = {}
    for blk, tgt, m in msgs:
        d.setdefault(blk, []).append((tgt, m))
    return {b: sorted(x) for b, x in d.items()}


def subseq(a, b):
    """a is b with some items left out, the rest in b's order"""
    it = iter(b)
    return all(x in it for x in a)


def post_order(before, after, posts, how):
    """the posts in the order a stock roll user's taps send them. "write" (one TR detent, a tap): every removal first
    (kind 2, by id), then every add (kind 1, the new event) in step order, as tapping steps off, then on: in Step Mode
    the order decides whether a step added just after a removed next note plays this pass. "move" (BL): each moved
    event once, kind 1, as it now is. Returns (ok, removals, adds)."""
    kinds = [p[0x18] for p in posts]
    ids_after, ids_before = {id_of(b) for b in after}, {id_of(b) for b in before}
    gone = sorted(id_of(b) for b in before if id_of(b) not in ids_after)
    added = sorted((b for b in after if id_of(b) not in ids_before), key=start_of)
    if how == "write":
        nd = len(gone)
        return (kinds == [2] * nd + [1] * len(added) and sorted(id_of(p[:0x18]) for p in posts[:nd]) == gone
                and [p[:0x18] for p in posts[nd:]] == added), nd, len(added)
    if how == "move":
        moved = sorted(b for b in after if id_of(b) in ids_before and b not in before)
        return set(kinds) == {1} and sorted(p[:0x18] for p in posts) == moved and not gone and not added, 0, len(moved)
    return True, 0, 0


# ====================================================================================== bank 2 live
v = boot(True)
rec = Rec()
hooks(v, rec)
install(v, old_events(1), 1)
v.open_roll(0, 0)
v.steps(4)
OLD_LAYER = {sm: sorted(old_events(sm), key=start_of) for sm in (0, 1)}   # stock's insert: after the equal starts
check("the shared state: cell 1 is EUCLID (the header reads EUCLID), 13 events on pads 1 / 2 / 3, the engine's copy == "
      "the layer", v.e.cstr(v.pv + 0xE230 + 0x65) == "EUCLID" and v.raw(0, 0) == OLD_LAYER[1]
      and engine_list(v) == OLD_LAYER[1], (v.e.cstr(v.pv + 0xE230 + 0x65), len(v.raw(0, 0))))

A = {sm: forked(lambda: run(v, rec, old_events(sm), sm)) for sm in (1, 0)}
WRAP = {}
for sm in (1, 0):
    a_pad1 = [(blk, m[0]) for blk, tgt, m in notes_of(A[sm]["pads"]) if tgt == 0]
    wraps = [blk for blk, off, sz, val in A[sm]["writes"] if off == 0x358 and blk > K]
    WRAP[sm] = wraps[0] if wraps else TOTAL
    check(f"no edit, Step Mode {'on' if sm else 'off'}: {len(A[sm]['notes'])} note-ons in {TOTAL} blocks, the loop wraps "
          f"at block {WRAP[sm]}, pad 1's step-5 note sounds across block {K} (the edit lands while it sounds); every pad "
          "note has its copy to 0x400", len(A[sm]["notes"]) >= 12 and wraps and 0 in open_at(A[sm]["pads"], K)
          and [m for _, _, m in copies_of(A[sm]["pads"])] == [m for _, _, m in notes_of(A[sm]["pads"])],
          (len(A[sm]["notes"]), wraps, a_pad1[:12]))
noedit = hashlib.sha1(A[1]["audio"].encode() + repr(A[1]["notes"]).encode()).hexdigest()

CASES = [
    ("TR up one detent (pad 1)", knob(2, 400), "write"),
    ("TR down one detent (pad 1)", knob(2, -400), "write"),
    ("TR up three detents in one turn (pad 1)", knob(2, 1200), None),
    ("BL up one detent (pad 1's ring turns, its sounding step's event moves)", knob(1, 400), "move"),
    ("BL down two detents (pad 1)", knob(1, -800), "move"),
    ("a tap on a dot, off -> on (pad 2, step 8)", tap((1, 1, 7)), "write"),
    ("a tap on a dot, on -> off (pad 1, step 5: the step sounding)", tap((1, 0, 4)), "write"),
    ("a tap on the panel's \"Step N\" line (pad 1, step 1 off)", tap((2, 0, 0)), "write"),
]
pre = lambda xs: [x for x in xs if x[0] < K]  # noqa: E731
post = lambda xs: [x for x in xs if x[0] >= K]  # noqa: E731
costs, both = {}, []
for label, fn, how in CASES:
    for sm in (0, 1):
        tag = f"{label}, Step Mode {'on' if sm else 'off'}"
        E = forked(lambda: run(v, rec, old_events(sm), sm, edit=fn))
        new = E["app_after"]
        B = forked(lambda: run(v, rec, new, sm))
        kind2_all = [p for p in E["posts"] if p[0x18] == 2 and id_of(p[:0x18]) == 0]
        cells = {(struct.unpack_from("<I", p, 0x1C)[0], struct.unpack_from("<H", p, 0x24)[0]) for p in E["posts"]}
        model, midx = replay(E["app_before"], E["posts"], E["idx_before"])
        check(f"{tag}: the layer changed ({len(E['app_before'])} -> {len(new)} events); the engine was posted "
              f"{len(E['posts'])} event(s), each for cell 1 layer 1 (0x10000, 0), no setting, no \"delete every event\"; "
              f"the posts replayed on the old layer with stock's list rules == the new layer",
              new != E["app_before"] and E["posts"] and not E["sets"] and not kind2_all and cells == {(0x10000, 0)}
              and model == new and E["blocks_in_edit"] == 0,
              (len(E["posts"]), len(E["sets"]), len(kind2_all), cells, E["blocks_in_edit"]))
        check(f"{tag}: the engine's copy == the layer, every byte, in order", E["eng_end"] == E["app_end"] == new,
              (len(E["eng_end"]), len(new)))
        if how:
            ok_, nd_, na_ = post_order(E["app_before"], new, E["posts"], how)
            both.append(bool(nd_ and na_))
            check(f"{tag}: the post order: " + (f"the {nd_} removal(s) first, then the {na_} add(s) in step order"
                  if how == "write" else f"each of the {na_} moved event(s) once, as it now is"), ok_,
                  [(p[0x18], id_of(p[:0x18]), start_of(p[:0x18])) for p in E["posts"]])
        check(f"{tag}: up to the edit, every note-on, routed message and play-field write == the run with no edit",
              pre(E["notes"]) == pre(A[sm]["notes"]) and pre(E["pads"]) == pre(A[sm]["pads"])
              and pre(E["writes"]) == pre(A[sm]["writes"]))
        # the notes sounding at the edit: they end as with no edit, or, where the same pad's next note (as this run plays
        # it) starts first, exactly as the engine ends a note at its pad's next one (a run with both, no edit)
        ends, ref = [], None
        for t in open_at(A[sm]["pads"], K):
            a_off, e_off, e_on = first(A[sm]["pads"], t, 0x12, K), first(E["pads"], t, 0x12, K), first(E["pads"], t, 0x11, K)
            want = a_off
            if e_on and a_off and e_on < a_off:
                if ref is None:
                    scale = 240 / UNITS[sm]
                    snd = [b for b in OLD_LAYER[sm] if (struct.unpack_from("<H", b, 2)[0] & 0xFF) in open_at(A[sm]["pads"], K)
                           and start_of(b) * scale <= E["rel"]]
                    last = {}
                    for b in snd:
                        last[struct.unpack_from("<H", b, 2)[0] & 0xFF] = b
                    extra = [b[:0xC] + struct.pack("<I", 0x7F000000 + i) + b[0x10:]   # its own id (an id is one event)
                             for i, b in enumerate(last.values()) if b not in new]
                    layer = sorted(new + extra, key=start_of)
                    ref = forked(lambda: run(v, rec, layer, sm))
                want = first(ref["pads"], t, 0x12, K)
            ends.append((t, e_off, a_off, want))
        check(f"{tag}: the notes sounding at the edit ({[(t, a) for t, _, a, _ in ends]}) end as with no edit, or at their "
              f"pad's next note exactly as with no edit ({[(t, w) for t, _, a, w in ends if w != a]}): no cut, no "
              "all-notes-off", ends and all(e_ == w for t, e_, a, w in ends), ends)
        check(f"{tag}: every pad note has its copy to 0x400; no other message routed from the edit on but the new-pattern "
              "run's (no setting reaches the sequence or 0x400)",
              [m for _, _, m in copies_of(E["pads"])] == [m for _, _, m in notes_of(E["pads"])]
              and post(others_of(E["pads"])) == post(others_of(B["pads"])),
              (len(copies_of(E["pads"])), len(notes_of(E["pads"])), post(others_of(E["pads"]))[:3]))
        check(f"{tag}: the play fields (+0x30, +0x58, +0x5c, +0x60, +0xc20, the pattern's base) written exactly as in a "
              "run with the new pattern from the start: no relaunch, no reposition", post(E["writes"]) == post(B["writes"]),
              (post(E["writes"])[:6], post(B["writes"])[:6]))
        _, e_rest = split(E["pads"], K)
        _, b_rest = split(B["pads"], K)
        if sm == 0:
            check(f"{tag}: from the edit on, every note-on ({len(post(E['notes']))}, every argument, in order) and every "
                  "other pad note == the run with the new pattern from the start: the sequence plays on, the playhead "
                  "never moved, each step plays as the new pattern has it", post(E["notes"]) == post(B["notes"])
                  and by_block(e_rest) == by_block(b_rest) and len(post(E["notes"])) >= 6,
                  (post(E["notes"])[:4], post(B["notes"])[:4]))
        else:
            w_ = WRAP[1]
            this = lambda xs: [x for x in xs if K <= x[0] <= w_]  # noqa: E731
            nxt = lambda xs: [x for x in xs if x[0] > w_]  # noqa: E731
            skipped = midx - B["idx"].get(K, -1)
            check(f"{tag}: Step Mode stretches (+0x5e), where seqfix.c leaves the play index to stock's list rules, as on a "
                  f"stock roll edit: the engine's index after the posts ({E['idx'].get(K)}) == those rules' ({midx}); this "
                  f"pass the note-ons are the new-pattern run's but the {skipped} step(s) that landed between the playhead "
                  f"and its next note (in order, same blocks and arguments); from the loop's wrap (block {w_}) every "
                  "note-on and pad note == that run's", E["idx"].get(K) == midx and skipped >= 0
                  and subseq(this(E["notes"]), this(B["notes"])) and len(this(B["notes"])) - len(this(E["notes"])) == skipped
                  and nxt(E["notes"]) == nxt(B["notes"]) and by_block(nxt(e_rest)) == by_block(nxt(b_rest))
                  and len(nxt(E["notes"])) >= 4,
                  (E["idx"].get(K), midx, B["idx"].get(K), len(this(B["notes"])), len(this(E["notes"])),
                   nxt(E["notes"])[:3], nxt(B["notes"])[:3]))
            costs[label] = (E["gui_ins"], E["audio_ins"] - A[1]["audio_ins"])

check("the post order is pinned: at least one single edit above removes and adds", any(both), both)

tlbr = {}
for label, fn in (("TL one detent (pad 2 current)", knob(0, 400)), ("BR one detent (the cursor)", knob(3, 400))):
    E = forked(lambda: run(v, rec, old_events(1), 1, edit=fn))
    tlbr[label[:2]] = E["gui_ins"]
    check(f"{label}: nothing posted, the layer and the engine's copy unchanged, the whole run (audio, note-ons, routed "
          "messages, play fields) == the run with no edit", not E["posts"] and not E["sets"]
          and E["app_after"] == E["eng_end"] == OLD_LAYER[1] and E["audio"] == A[1]["audio"]
          and E["notes"] == A[1]["notes"] and E["pads"] == A[1]["pads"] and E["writes"] == A[1]["writes"],
          (len(E["posts"]), len(E["sets"])))


# ---- the transport stopped: edits, then play
def stopped_edits(v_):
    v_.knob(2, 400)
    v_.knob(1, 400)
    v_.hit = (1, 1, 7)
    v_.touch(4, 100, 100)
    v_.touch(6, 100, 100)
    v_.hit = None


def stopped_case():
    o = run(v, rec, old_events(1), 1, stopped_edit=stopped_edits)
    v.s.call(0x08090704, v.e.r32(fwrig.DISK_OBJ + 0x2BC) & 0xFFFFFFFF, APP + 0x1840)   # Save: the live project to disk
    ok, one, xml = v.s.save_project()
    o["xml"] = xml if ok and one else b""
    return o


S = forked(stopped_case)
SB = forked(lambda: run(v, rec, S["app_after"], 1))
check(f"transport stopped: TR, BL and a tap posted {len(S['stopped_posts'])} event(s), no setting; replayed with stock's "
      "list rules they give the layer, and the engine's copy == the layer", S["stopped_posts"] and not S["stopped_sets"]
      and S["eng_after"] == S["app_after"] and replay(OLD_LAYER[1], S["stopped_posts"])[0] == S["app_after"]
      and S["app_after"] != OLD_LAYER[1], (len(S["stopped_posts"]), len(S["stopped_sets"])))
check("...then played: audio and every note-on == the same pattern loaded and played", S["audio"] == SB["audio"]
      and S["notes"] == SB["notes"] and len(S["notes"]) >= 12, (S["audio"], SB["audio"]))
m_ = re.search(rb'<cell row="0" column="0" layer="1" seqsublayer="0" type="noteseq">(.*?)</cell>', S["xml"], re.S)
check(f"...saved: sequence 1's layer holds the {len(S['app_after'])} events after the edits and euclid=\"1\" (the "
      "live project, not a stale copy)", m_ is not None and m_.group(1).count(b"<seqevent ") == len(S["app_after"])
      and b'euclid="1"' in m_.group(1), (m_ and m_.group(1).count(b"<seqevent "), len(S["app_after"])))
stopped = hashlib.sha1(b"".join(S["app_after"]) + S["xml"]).hexdigest()

# ---- costs
gui = max(c[0] for c in costs.values())
aud = max(c[1] for c in costs.values())
tr1 = costs[CASES[0][0]]
print("costs, Step Mode on (GUI instructions of the edit / audio instructions the edit adds to the block that applies "
      "it): " + "; ".join(f"{k.split(' (')[0]} {g_:,} / {a_:,}" for k, (g_, a_) in costs.items()))
print(f"costs, TL / BR one detent (GUI instructions): {tlbr['TL']:,} / {tlbr['BR']:,}")
del v
gc.collect()

# ====================================================================================== another cell, another pattern
# sequence 15 (row 3, column 2: row != column, so a swapped engine id lands on sequence 10) on pattern C (layer 2: an
# edit sent to layer 0 or 1 lands elsewhere), Step Mode off: every post goes to that cell and layer, the engine's copy
# of it == the app's, every other engine list (each sequence's four patterns) is untouched, and from the edit on every
# note-on == the run with the new pattern from the start
OC = (3, 2, 2)
w = boot(True, OC[0], OC[1])
w.layer = OC[2]
wr = Rec()
hooks(w, wr)
install(w, old_events(0), 0)
w.open_roll(OC[0], OC[1])
w.steps(4)
WCELL = (0x10000 | OC[0] << 8 | OC[1], OC[2])
check(f"sequence 15, pattern C: EUCLID (the header reads EUCLID), the layer holds the 13 events, the engine's copy of "
      f"that pattern == the layer, the other patterns empty ({len(w.seqs)} engine sequences)",
      w.e.cstr(w.pv + 0xE230 + 0x65) == "EUCLID" and w.raw(*lane(w)) == OLD_LAYER[0] and engine_list(w) == OLD_LAYER[0]
      and not any(engine_list(w, w.q, layer) for layer in range(4) if layer != OC[2]) and len(w.seqs) == 16,
      (w.e.cstr(w.pv + 0xE230 + 0x65), len(w.raw(*lane(w))), len(engine_list(w)), len(w.seqs)))
WA = forked(lambda: run(w, wr, old_events(0), 0))
check(f"sequence 15, pattern C, no edit: it plays ({len(WA['notes'])} note-ons in {TOTAL} blocks)", len(WA["notes"]) >= 12,
      len(WA["notes"]))
for label, fn, how in (("TR up one detent (pad 1)", knob(2, 400), "write"),
                       ("TR up three detents in one turn (pad 1)", knob(2, 1200), None),
                       ("BL up one detent (pad 1)", knob(1, 400), "move"),
                       ("a tap on a dot, off -> on (pad 2, step 8)", tap((1, 1, 7)), "write")):
    tag = f"sequence 15, pattern C, {label}"
    E = forked(lambda: run(w, wr, old_events(0), 0, edit=fn, others_too=True))
    new = E["app_after"]
    B = forked(lambda: run(w, wr, new, 0))
    cells = [(struct.unpack_from("<I", p, 0x1C)[0], struct.unpack_from("<H", p, 0x24)[0]) for p in E["posts"]]
    ok_, nd_, na_ = post_order(E["app_before"], new, E["posts"], how)
    check(f"{tag}: the layer changed; {len(E['posts'])} post(s), each for {WCELL[0]:#x} layer {WCELL[1]} (the cell's "
          "engine id, the shown pattern), no setting; replayed with stock's list rules they give the layer; the post "
          "order as a roll user's taps", new != E["app_before"] and E["posts"] and not E["sets"]
          and set(cells) == {WCELL} and replay(E["app_before"], E["posts"])[0] == new and ok_,
          ([(hex(c), la) for c, la in sorted(set(cells))], len(E["sets"]), ok_))
    check(f"{tag}: the engine's copy of that pattern == the layer, every byte, in order; every other engine list (all "
          "sequences, all four patterns) unchanged", E["eng_end"] == E["app_end"] == new and E["others_same"],
          (len(E["eng_end"]), len(new), E["others_same"]))
    check(f"{tag}: up to the edit every note-on == the run with no edit; from the edit on every note-on "
          f"({len(post(E['notes']))}, every argument, in order) == the run with the new pattern from the start",
          pre(E["notes"]) == pre(WA["notes"]) and post(E["notes"]) == post(B["notes"]) and len(post(E["notes"])) >= 6,
          (post(E["notes"])[:3], post(B["notes"])[:3]))

# a moved event with id 0 (an update by id 0 empties the engine's layer): nothing goes event by event, the layer is
# sent whole as before (FUN_080985a0), and the engine's copy == the layer. The id is written as 0 in both copies (the
# app's list and the engine's): an id-0 event added through the list call gets a fresh id.
def id0(v_):
    ident = id_of(old_events(0)[0])                  # pad 1, step 1
    r, c, layer = lane(v_)
    for lst in (v_.store(r, c, layer) + 0x18, pat(v_) + 0xC):
        pool = v_.e.r32(v_.e.r32(lst + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
        for k in range(v_.e.r32(lst + 4)):
            a = pool + 0x18 * (v_.e.r16((v_.e.r32(lst) & 0xFFFFFFFF) + 2 * k) & 0x3FFF)
            if v_.e.r32(a + 0xC) & 0xFFFFFFFF == ident:
                v_.uc.mem_write(a + 0xC, bytes(4))


E = forked(lambda: run(w, wr, old_events(0), 0, edit=knob(1, 400), others_too=True, prep=id0))
upd0 = [p for p in E["posts"] if p[0x18] == 1 and id_of(p[:0x18]) == 0]
check("sequence 15, pattern C, BL up one detent with a pad-1 event of id 0: the layer sent whole (its settings posted, "
      "a \"delete every event\" first), the engine's copy == the layer, every other engine list unchanged",
      sum(id_of(b) == 0 for b in E["app_before"]) == 1 and E["app_after"] != E["app_before"] and E["sets"] and E["posts"] and E["posts"][0][0x18] == 2
      and id_of(E["posts"][0][:0x18]) == 0 and E["eng_end"] == E["app_end"] == E["app_after"] and E["others_same"],
      (len(E["sets"]), len(E["posts"]), len(upd0), E["posts"] and (E["posts"][0][0x18], id_of(E["posts"][0][:0x18]))))

# ====================================================================================== bank 2 erased
z = boot(False)
zr = Rec()
hooks(z, zr)
install(z, old_events(1), 1)
z.open_roll(0, 0)
z.steps(4)
Z = forked(lambda: run(z, zr, old_events(1), 1, edit=knob(2, 400)))
nob2d = hashlib.sha1(Z["audio"].encode() + repr(Z["notes"]).encode() + b"".join(Z["app_end"])).hexdigest()

if DIGESTS:
    print(f'BASE = {{"noedit": "{noedit}", "stopped": "{stopped}", "nob2": "{nob2d}"}}  TR {tr1[0]} / {tr1[1]}  max {gui} / {aud}'
          f'  TL {tlbr["TL"]}  BR {tlbr["BR"]}')
    sys.exit(0)
check(f"no edit: the audio and every note-on == the base build's ({BASE['noedit'][:12]})", noedit == BASE["noedit"], noedit)
check(f"transport stopped: the layer after the edits and the project's saved file == the base build's "
      f"({BASE['stopped'][:12]})", stopped == BASE["stopped"], stopped)
check(f"bank 2 erased: the EUCLID sequence plays, a TR turn on its roll is stock's knob; audio, note-ons and the layer "
      f"== the base build's ({BASE['nob2'][:12]})", nob2d == BASE["nob2"], nob2d)
check(f"costs: one TR detent {tr1[0]:,} GUI instructions (ceiling {TR_GUI:,}), every edit above <= {GUI_CEILING:,} "
      f"(max {gui:,}); the audio instructions an edit adds to the block applying it <= {AUDIO_CEILING:,} (max {aud:,})",
      tr1[0] <= TR_GUI and gui <= GUI_CEILING and aud <= AUDIO_CEILING, (tr1, gui, aud))
check(f"costs: a TL / BR detent (nothing edited) {tlbr['TL']:,} / {tlbr['BR']:,} GUI instructions, no more than the base "
      f"build's {BASE_TLBR['TL']:,} / {BASE_TLBR['BR']:,}", all(tlbr[k] <= BASE_TLBR[k] for k in BASE_TLBR), tlbr)

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
