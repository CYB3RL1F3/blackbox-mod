"""CYBER2.10, .clipgrp and .seqgrp requests and a name that is taken (saveload.c), on test_saveload.py's rig (slrig.py): the
whole firmware, an exFAT card behind the firmware's own FatFs, stand-ins for what the files hold (that: test_clipgrp*.py,
test_seqgrp*.py). The screens: test_grpui.py.

  ask      a save on a free name writes it; on a taken one, in any case, it says so and writes nothing at all to the card; a
           folder or a locked file of that name: the next number. All four kinds
  replace  the same name with the new content, nothing beside it, no cluster lost; the new file is whole and closed before the
           old one is touched; a "(new)" that is there already is not
  cut      the card gone at each write of a REPLACE: the old file or the new one is there, whole; full at every size of what is
           left: said, the old file whole, nothing beside it
  groups   read a pass at a time; 2.11: a .clipgrp has one pass more, the 16 pads it replaces written for UNDO; begun by the GUI's next frame; the missing WAVs said when it has ended; one load at a time on each
           grid, of either kind; a project load, Pack, Clean: neither read nor waiting after it; the card changed in the slot
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import collections
import struct
import time

from slrig import *  # noqa: F403

if "cg_snap" not in S:
    check("this build has .clipgrp and .seqgrp files", False)
    print("1 FAIL")
    sys.exit(1)

KINDS = ((CLIP, 0x12, "\\Clips", ".clip"), (SEQ, 0x103, "\\Sequences", ".seq"), (CLIPS, 0, "\\Clips", ".clipgrp"),
         (SEQS, 0x100, "\\Sequences", ".seqgrp"))


def saved(kind, ident, folder, stem, how, **kw):
    r = save(kind, ident, folder, stem, how)
    return finish(**kw) if r == WAIT else dict(status=r, name="")


# ------------------------------------------------------------------------------------------------ ask, replace
for kind, ident, folder, ext in KINDS:
    fresh()
    setc(cells=3)
    other = {f"{folder}\\bass 2{ext}": b"another", "\\k.wav": b"k" * 1500}
    card = new_card(other)
    a = saved(kind, ident, folder, "Bass", ASK)
    t = card.tree()
    old = t.get(f"{folder}\\Bass{ext}", b"")
    check(f"{ext}: SL_ASK on a free name: written", a == dict(kind=kind, op=SAVE, status=OK, id=ident, more=0, name=f"Bass{ext}")
          and len(old) > 200 and all(t[k] == v for k, v in other.items()), a)
    before, n = bytes(card.img.d), len(card.ops)
    writes = getc("writes", kind & 1, group=kind >> 1)
    a = saved(kind, ident, folder, "bASS", ASK)
    check("... on a taken one: said, with the name; not a write to the card, nothing asked of the pad's or the grid's text",
          a["status"] == EXISTS and a["name"] == f"bASS{ext}" and bytes(card.img.d) == before
          and all(o[0] == "r" for o in card.ops[n:]) and getc("writes", kind & 1, group=kind >> 1) == writes, a)
    setc(cells=9)
    a, b = saved(kind, ident, folder, "Bass", KEEP), saved(kind, ident, folder, "Bass", KEEP)
    t = card.tree()
    check("... SL_KEEP: the next free number, the first file as it was", (a["name"], b["name"]) == (f"Bass 3{ext}", f"Bass 4{ext}")
          and t[f"{folder}\\Bass{ext}"] == old and all(t[k] == v for k, v in other.items()), (a, b))
    new = t[f"{folder}\\Bass 3{ext}"]
    names = sorted(t)
    a = saved(kind, ident, folder, "Bass", REPLACE)
    t = card.tree()
    check("... SL_REPLACE: that name with the new content, no file more or less, no cluster lost", a["status"] == OK
          and a["name"] == f"Bass{ext}" and t[f"{folder}\\Bass{ext}"] == new != old and sorted(t) == names
          and all(t[k] == v for k, v in other.items()) and card.check() and not card.bad, (a, names, sorted(t)))
    a = saved(kind, ident, folder, "Fresh", REPLACE)
    check("... SL_REPLACE, the old one gone meanwhile: the name asked for", a["status"] == OK and a["name"] == f"Fresh{ext}"
          and card.tree().get(f"{folder}\\Fresh{ext}") == new and len(card.tree()) == len(names) + 1, a)

fresh()
setc(cells=3)
S31 = "A234567890123456789012345678901"
card = new_card({"\\Clips\\Pads.clipgrp": None, "\\Clips\\Lock.clipgrp": b"locked", "\\Clips\\Set.clipgrp": b"old " * 300,
                 "\\Clips\\Set (new).clipgrp": b"left by hand", f"\\Clips\\{S31}.clipgrp": b"long"})
u16 = "Lock.clipgrp".encode("utf-16le")
at = card.img.d.index(u16[:30]) - 2 - 64                     # its entry: the file's own word, FatFs's AM_RDO
d = card.img.d
struct.pack_into("<H", d, at + 4, 0x21)
i, k = 0, 32 * (d[at + 1] + 1)
struct.pack_into("<H", d, at + 2, cardrig._sum16(bytes(d[at:at + k])))
got = [saved(CLIPS, 0, "\\Clips", x, ASK) for x in ("Pads", "Lock")]
check("a folder, a locked file of that name: no question, the next number, both as they were", [(x["status"], x["name"]) for x in got] == [
    (OK, "Pads 2.clipgrp"), (OK, "Lock 2.clipgrp")] and card.tree()["\\Clips\\Lock.clipgrp"] == b"locked", got)
order = []
UNLINK, RENAME = 0x0808748E, 0x080876C8
path = lambda a: bytes(uc.mem_read(a, 256)).split(b"\0")[0].decode("latin1")  # noqa: E731


def seen(u, a, z, d):
    if a == UNLINK:
        order.append(("unlink", path(e.arg(0)), card.tree()))
    else:
        order.append(("rename", path(e.arg(0)), path(e.arg(1)), card.tree()))


hooks = [uc.hook_add(UC_HOOK_CODE, seen, begin=a, end=a) for a in (UNLINK, RENAME)]
got = [saved(CLIPS, 0, "\\Clips", x, REPLACE) for x in ("Set", S31)]
for h in hooks:
    uc.hook_del(h)
t = card.tree()
text_ = t["\\Clips\\Set.clipgrp"]
beside = ("\\Clips\\Set (new 2).clipgrp", f"\\Clips\\{S31[:25]} (new).clipgrp")
check("REPLACE: the new file whole on the card before the old one goes, then its name; a (new) of that name is another file's; 31 characters",
      [x["status"] for x in got] == [OK, OK] and len(text_) > 200 and [o[:-1] for o in order] == [
          ("unlink", "\\Clips\\Set.clipgrp"), ("rename", beside[0], "\\Clips\\Set.clipgrp"),
          ("unlink", f"\\Clips\\{S31}.clipgrp"), ("rename", beside[1], f"\\Clips\\{S31}.clipgrp")]
      and order[0][2][beside[0]] == text_ and order[0][2]["\\Clips\\Set.clipgrp"] == b"old " * 300
      and order[1][3][beside[0]] == text_ and t["\\Clips\\Set (new).clipgrp"] == b"left by hand"
      and t[f"\\Clips\\{S31}.clipgrp"] == text_ and not [k for k in t if k in beside] and card.check(), (got, [o[:-1] for o in order], sorted(t)))


# ------------------------------------------------------------------------------------------------ the card cut, full
def there(img):
    """every file whose entry is whole -> {path: bytes}: what a device finds after the card was pulled"""
    out = {}

    def walk(chain, at):
        raw = b"".join(bytes(img.cluster(c)) for c in chain)
        i = 0
        while i < len(raw) and raw[i]:
            k = raw[i + 1] + 1 if raw[i] == 0x85 else 1
            x = raw[i:i + 32 * k]
            if raw[i] == 0x85 and k > 2 and len(x) == 32 * k and x[32] == 0xC0 and cardrig._sum16(x) == struct.unpack_from("<H", x, 2)[0]:
                name = b"".join(x[32 * j + 2:32 * j + 32] for j in range(2, k)).decode("utf-16le")[:x[35]]
                first, size = struct.unpack_from("<I", x, 52)[0], struct.unpack_from("<Q", x, 56)[0]
                c = img.chain(first, size, x[33] & 2) if first else []
                if x[4] & 0x10:
                    walk(c, at + "\\" + name)
                else:
                    out[at + "\\" + name] = b"".join(bytes(img.cluster(y)) for y in c)[:size]
            else:
                k = 1
            i += 32 * k
    walk(img._root(), "")
    return out


fresh()
OLD, KEPT = b"the old one " * 150, {"\\k.wav": b"k" * 1500, "\\Clips\\Kick.clip": b"c" * 700}
for kind, ident, folder, ext in (KINDS[0], KINDS[3]):
    target = f"{folder}\\Bass{ext}"
    setc(cells=6)
    card = new_card({target: OLD, **KEPT}, 200, 1)
    card.ops.clear()
    saved(kind, ident, folder, "Bass", REPLACE)
    NEW = card.tree()[target]
    writes, seen_, bad = sum(o[0] == "w" for o in card.ops), collections.Counter(), []
    for n, one_only in [(n, x) for x in (False, True) for n in range(1, writes + 1)]:
        card = new_card({target: OLD, **KEPT}, 200, 1)
        assert save(kind, ident, folder, "Bass", REPLACE) == WAIT
        card.fail_after = n
        if one_only:                                         # (the writes after it work again)
            def write():
                card.write()
                if card.fail_after == 0:
                    card.fail_after = None
            e.stubs[cardrig.SD_WRITE] = write
        r = finish(frames=False)
        card.fail_after = None
        e.stubs[cardrig.SD_WRITE] = card.write
        t = there(card.img)
        mine = [k for k in t if k not in KEPT]
        whole = [k for k in mine if t[k] in (OLD, NEW)]
        seen_[("once: " if one_only else "") + ("old" if t.get(target) == OLD else "new" if t.get(target) == NEW else "beside") + "/" + "OK WAIT BUSY ROOM CARD FULL BAD WAV ZONES".split()[r["status"]]] += 1
        if not whole or any(t.get(k) != v for k, v in KEPT.items()) or r["status"] == OK and r["name"] not in [k.split("\\")[-1] for k in whole]:
            bad.append((n, one_only, r, {k: len(v) for k, v in t.items()}))
        # ... and the unit goes on with the card as it is: the next save is written
        card.mount()
        r = saved(kind, ident, folder, "Next", ASK, frames=False)
        if r["status"] != OK or there(card.img).get(f"{folder}\\Next{ext}") != NEW:
            bad.append((n, one_only, "after it", r))
    check(f"{ext}: the card gone at each of the {writes} writes of a REPLACE, or one of them failing alone: the old or the new file is there, whole, the "
          f"others too; said "
          f"({dict(seen_)})", not bad and any(k.startswith("old") for k in seen_) and any(k.startswith("beside") for k in seen_)
          and any(k.startswith("once: new") for k in seen_), (seen_, bad[:3]))
    seen_, bad = collections.Counter(), []
    for free in range(0, 40):
        setc(cells=24)
        card = new_card({target: OLD, **KEPT}, 200, 1)
        spare = card.img.free() - free
        card = new_card({target: OLD, **KEPT, "\\fill.bin": b"f" * (spare * 512)}, 200, 1)
        r = saved(kind, ident, folder, "Bass", REPLACE, frames=False)
        t = card.tree()
        seen_[r["status"]] += 1
        good = card.check() and set(t) == {target, folder, "\\Clips", "\\fill.bin", *KEPT} and (t[target] == OLD) == (r["status"] == FULL)
        if not good or r["status"] not in (OK, FULL) or r["status"] == OK and len(t[target]) < 4000:
            bad.append((free, r, sorted(t)))
    check(f"{ext}: the card full at every size of what is left ({seen_[FULL]} of them too small): said, the old file whole, nothing beside it",
          not bad and seen_[FULL] > 8 and seen_[OK] > 3, (seen_, bad[:2]))

# ------------------------------------------------------------------------------------------------ groups: a load
fresh()
setc(cells=20)
card = new_card()
for kind, ident, folder, ext in KINDS:
    assert saved(kind, ident, folder, "Set", ASK)["status"] == OK
FILES_ = dict(card.tree())
GOOD = snapshot()
for g, (kind, ident, folder, ext) in enumerate(KINDS[2:]):
    at, singles = dict(group=1), getc("reads", g)
    n = len(card.ops)
    r0 = load(kind, ident, f"{folder}\\Set{ext}")
    disk()
    one = getc("reads", g, **at), gui("sl_busy")
    disk()
    two = getc("reads", g, **at), getc("begins", g, **at), result()
    if kind == CLIPS:
        frame()                                              # read, not begun: the pads it replaces are not on the card yet
        early = getc("begins", g, **at), result(), gui("sl_busy"), undo_files()
        disk()
        old = undo_files()
        check(f"a {ext}: a GUI frame after its read does not begin it; the next pass writes the 16 pads for UNDO, and begins nothing either",
              early == (0, None, 1, {}) and list(old) == [UNDO1] and holds(old[UNDO1], 0xFFFF) and result() is None and gui("sl_busy") == 1
              and (getc("reads", g, **at), getc("begins", g, **at)) == (1, 0), (early, list(old)))
    frame()
    r = result()
    check(f"a {ext}: its read asked again a pass later, begun by the GUI's next frame, on the page's id", r0 == WAIT and one == (0, 1)
          and two == (1, 0, None) and any(o[0] == "w" for o in card.ops[n:]) == (kind == CLIPS) and r == dict(kind=kind, op=LOAD, status=OK, id=ident, more=0, name=f"Set{ext}")
          and getc("begins", g, **at) == 1 and getc("on", g, **at) == ident and getc("reads", g) == singles, (r0, one, two, r))
    # it waits: the other kind of its grid, and its own, are refused; saves and the other grid are not
    setc(group=1, begin_ret=[WAIT] * 2, frame_ret=[WAIT] * 2)
    load(kind, ident, f"{folder}\\Set{ext}")
    for _ in range(3 - g):                                   # (a .clipgrp: UNDO's too)
        disk()
    frame()
    assert getc("active", g, **at) == 1
    single, other = KINDS[g], KINDS[1 - g]
    w = [gui("sl_waiting", g, x | (g << 8)) for x in (0, 0x12, 0x33)] + [gui("sl_waiting", 1 - g, x | (1 - g << 8)) for x in (0, 0x12)]
    refused = load(kind, ident, f"{folder}\\Set{ext}"), load(single[0], single[1], f"{folder}\\Set{single[3]}")
    beside = [saved(kind, ident, folder, "While", ASK)]
    disk()                                                   # (the save's pass has the heap until the next one: sf_open asks)
    beside.append(load(other[0], other[1], f"{other[2]}\\Set{other[3]}"))
    r = finish()
    check("... it waits for its bar: every pad / sequence of its page is told so, none of the other's; its grid takes no other load of either "
          "kind; a save and the other grid's load go on", w == [1, 1, 1, 0, 0] and refused == (BUSY, BUSY) and beside[0]["status"] == OK
          and beside[1] == WAIT and r["status"] == OK and r["kind"] == other[0] and gui("sl_busy") == 0, (w, refused, beside, r))
    setc(group=1, frame_ret=[OK] * 2, begin_ret=[OK] * 2)
    frame()
    r = result()
    check("... then it ends, once", r == dict(kind=kind, op=LOAD, status=OK, id=ident, more=0, name=f"Set{ext}") and result() is None
          and gui("sl_waiting", g, g << 8) == 0, r)
    # the other way round: a single one that waits keeps the group out
    setc(begin_ret=[WAIT] * 2, frame_ret=[WAIT] * 2)
    assert load(single[0], single[1], f"{folder}\\Set{single[3]}") == WAIT
    disk(), disk(), frame()
    r = load(kind, ident, f"{folder}\\Set{ext}")
    setc(frame_ret=[OK] * 2, begin_ret=[OK] * 2)
    frame()
    check(f"a {single[3]} that waits: no {ext} meanwhile", r == BUSY and result()["kind"] == single[0])

# the WAVs that are missing
for wait in (0, 1):
    setc(group=1, read_ret=[SOME, OK], begin_ret=[WAIT if wait else OK] * 2, frame_ret=[WAIT] * 2)
    load(CLIPS, 0, "\\Clips\\Set.clipgrp")
    n = getc("begins", 0, group=1)
    disk(), disk(), frame()                                  # read, WAVs missing: like any, UNDO's file first
    mid = result(), gui("sl_busy"), getc("begins", 0, group=1) - n
    disk(), frame()
    early = result()
    if wait:
        frame()
        setc(group=1, frame_ret=[OK] * 2)
        frame()
        late = result()
    r = late if wait else early
    check(f"a .clipgrp with WAVs missing{', waiting for the bar' * wait}: begun as any, said at its end with the first name",
          mid == (None, 1, 0) and (early is None) == bool(wait) and r and r["status"] == SOME and r["more"] == 3 and r["name"].endswith("gone.wav"),
          (mid, early, r))
setc(group=1, frame_ret=[ROOM] * 2, begin_ret=[WAIT] * 2)
load(CLIPS, 0, "\\Clips\\Set.clipgrp")
r = finish()
check("... it could not start after all: why, not the WAVs", r["status"] == ROOM, r)
setc(group=1, read_ret=[OK] * 2, frame_ret=[OK] * 2, begin_ret=[OK] * 2, longval=0)
load(CLIPS, 0, "\\Clips\\Set.clipgrp")
r = finish()
check("... the next one has nothing of it left", r["status"] == OK and r["name"] == "Set.clipgrp" and r["more"] == 0, r)
setc(group=1, longval=ROOM)
r = load(SEQS, 0x100, "\\Sequences\\Set.seqgrp"), gui("sl_busy")
setc(group=1, longval=0)
check("no room for the held patterns: said at once, nothing queued", r == (ROOM, 0) and ring()[0] == ring()[1], r)
setc(group=1, snap_ret=[ROOM, ROOM])
r = [save(k, i, f, "No", ASK) for k, i, f, x in KINDS[2:]]
check("a page that cannot be saved now: said at once, nothing queued", r == [ROOM, ROOM] and not gui("sl_busy"), r)
setc(group=1, snap_ret=[OK, OK])

# the card changed in the slot between two passes: from the start, once
passes = []
orig = e.stubs[S["cg_read"]]


def cg_read():
    passes.append(e.r16(e.arg(2)))
    if len(passes) == 2:
        uc.mem_write(e.arg(2), struct.pack("<H", 7))
        e.ret(CARD)
    else:
        orig()


e.stubs[S["cg_read"]] = cg_read
load(CLIPS, 0, "\\Clips\\Set.clipgrp")
r = finish()
check("the card's error in a group's second pass: the card looked at again, all of it from the start", r["status"] == OK
      and passes == [0, 1, 0, 1], (r, passes))
passes.clear()
e.stubs[S["cg_read"]] = lambda: (passes.append(1), e.ret(CARD))
load(CLIPS, 0, "\\Clips\\Set.clipgrp")
r = finish()
check("... a second time: said", r["status"] == CARD and r["name"] == "Set.clipgrp" and len(passes) == 2, (r, passes))
e.stubs[S["cg_read"]] = orig

# ------------------------------------------------------------------------------------------------ groups: a project load, Pack, Clean
STEP = 0x08092F5C
real = e.stubs.get(STEP)
ran = []


def stock_step():
    r, w = ring()
    if r != w:
        ran.append((uc.mem_read(DISK + 0x24 + (r & 15) * 16, 1)[0], [getc("active", i, group=j) for j in (0, 1) for i in (0, 1)],
                    [getc("begins", i, group=1) for i in (0, 1)]))
        e.w32(DISK + 0x120, r + 1)
    e.ret()


START, bad = GOOD, []
uc.ctl_flush_tb()
for kind, ident, folder, ext in KINDS[2:]:
    g = kind & 1
    for cmd in (0x22, 0x23, 0x24):
        for steps in range(9):                               # (a .clipgrp is begun by the 6th half pass, a .seqgrp by the 4th)
            for slow in (0, 3):
                restore(START)
                uc.ctl_flush_tb()
                e.stubs[STEP] = stock_step
                ran.clear()
                setc(group=1, begin_ret=[WAIT] * 2, frame_ret=[WAIT] * 2, read_ret=[SOME, OK])
                assert load(kind, ident, f"{folder}\\Set{ext}") == WAIT
                for i in range(steps):
                    frame() if i & 1 else disk()
                r_, w_ = ring()
                uc.mem_write(DISK + 0x20 + (w_ & 15) * 16, struct.pack("<IBB", 0, cmd, 0))
                e.w32(DISK + 0x124, w_ + 1)
                began = getc("begins", g, group=1)
                if began != (steps >= (4 if g else 6)):
                    bad.append((ext, hex(cmd), steps, "begun", began))
                setc(group=1, cancel_ret=[slow, slow])
                got = []
                for i in range(14):
                    disk()
                    if not ran and load(kind, ident, f"{folder}\\Set{ext}") != BUSY:
                        bad.append((ext, hex(cmd), steps, "a load started"))
                    frame()
                    x = result()
                    got += [x["status"]] if x else []
                if [x[0] for x in ran] != [cmd] or any(ran[0][1]) or getc("begins", g, group=1) != began or got != [BUSY]:
                    bad.append((ext, hex(cmd), steps, slow, ran[:], began, got))
if real:
    e.stubs[STEP] = real
else:
    del e.stubs[STEP]
check("Load project, Pack, Clean pressed after each of a group load's first 9 half passes, let go at once or slowly: stock's command runs once "
      "with nothing of it under way or begun after; said once", not bad, bad[:3])
check("no crash, no wild access", not s.b.crashes and not s.b.wild, (s.b.crashes, s.b.wild[:3]))
print(f"-- {time.time() - T0:.0f} s")
print("%d FAIL" % len(FAILS) if FAILS else "all pass")
sys.exit(bool(FAILS))
