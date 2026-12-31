"""The .clip / .seq screens (saveload_ui.c), second part: what must not change. The rig is test_saveload_ui.py's.
Checked, on whole GUI frames with the real firmware:
 - the browser on WAVs (from the Record page's Load) and on MIDI files (the app's own message): the same calls, rows,
   folder and choice, and the same picture to the last pixel at every step, as a unit whose browser view has stock's two
   handlers put back; before the .clip browser was ever opened, and after it was (Play left on, a folder and an entry
   chosen, a file renamed in it);
 - a .clip name still on the WAV browser's list is never loaded as a sample;
 - nothing under way: slu_frame is a handful of instructions a frame, and none before the first use;
 - bank 2 erased (no BBEXTRA.BIN): the browser's, the Mode lists' and the grid cells' tables are stock's, the grid's
   button blank, the Mode lists nine names, and not one instruction of bank 2 runs on any of these screens.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct
import time

from unicorn import UC_HOOK_CODE

import test_saveload_ui as T
from test_saveload_ui import BROWSER, GRID, OK, REC, SCRATCH, WAVE, PADEDIT, Unit, check, clip

STOCK = (0x080B3195, 0x080B2E29)                              # the browser view's notify and messages


def stock_view(u):
    """the browser view's own handlers back to stock's, in a copy of its table"""
    vt = u.r32(u.bv)
    new = SCRATCH + 0xB00
    u.uc.mem_write(new, bytes(u.uc.mem_read(vt, 0x40)))
    u.uc.mem_write(new + 0x30, struct.pack("<II", *STOCK))
    u.uc.mem_write(u.bv, struct.pack("<I", new))


def look(u):
    """the browser as it is: what is on the glass, the rows, the folder, the choice, what stock was asked"""
    rows = tuple(u.cstr(u.bv + 0x3B4 + i * 0x58 + 0x31, 32) for i in range(7))
    return (hash(u.glass()), u.screen(), u.folder(), u.names(), u.r32(u.bv + 0x6E8), rows, u.label(u.bv + 0x984),
            u.r8(u.bv + 0x984 + 0x96), u.menu(), u.take())


def wav_round(u, row):
    """a user's round in the WAV browser from two empty pads of that row, then the MIDI files' one"""
    out = []
    add = lambda: out.append(look(u))
    assert u.record(row, 2) == 4
    u.on(u.gui + REC + 0x97C, 10), add()
    if u.folder():
        u.head(1), add()
    u.pick("\\Kicks"), add()
    u.head(4), add()                                         # into it
    u.pick("kick1.wav"), add()
    u.steps(30), add()                                       # long enough for a preview
    u.head(3), add()                                         # Play on: the preview starts
    u.pick("kick0.wav")
    u.steps(30), add()
    for new, end in ((b"kick9", 285), (b"kick0", 285), (b"x", 30)):   # File, Rename: twice with Enter, then Cancel (the
        u.head(2), add()                                     # keyboard's Enter keeps another colour once it was used)
        u.tap(270, 144), add()
        u.uc.mem_write(SCRATCH + 0x7C0, new + b"\0")
        u.tcall(0x080C42AC, u.kb, SCRATCH + 0x7C0)
        u.tap(end, 201, 10), add()
    u.head(1), add()                                         # "^"
    u.pick("loop001.wav"), add()
    u.tap(160, 60, 6), add()                                 # a row touched
    if u.screen() == 8:
        u.pick("loop000.wav")
        u.head(4, 10), add()
    assert u.record(row, 1) == 4
    u.on(u.gui + REC + 0x97C, 10), add()                     # again: where it was left
    u.head(3), add()                                         # Play off
    u.head(0), add()                                         # "<-"
    u.seq(1, 1), u.goto(2), u.goto(0x12)
    u.uc.mem_write(SCRATCH + 0x700, struct.pack("<HHIHHI8x", 0x12, 0, 0x080CFBA4, 0x111, 0, 0))
    u.tcall(0x080A1718, T.APP, SCRATCH + 0x700)              # the app's message for a sequence's MIDI file
    u.steps(10), add()
    u.pick("tune.mid"), add()
    u.head(2), add()
    u.head(2), u.head(0), add()
    return out


def clip_round(u):
    """a user's round in the .clip browser, a Rename included"""
    u.record(1, 0)
    u.on(u.gui + REC + 0x97C, 10)
    u.head(3)                                                # the WAV browser's Play on
    u.pick("\\Kicks"), u.head(4)
    here = look(u)[2:]
    u.record(1, 0)
    ink = [u.r8(w + 0x87) for w in (u.state(), u.gui + REC + 0x97C)]
    if u.stock:                                              # CLIP never pressed here: the colour a stock button keeps
        u.uc.mem_write(u.state() + 0x87, bytes(ink[1:]))     # from its first press, as Load has it
        return here
    clip(u)
    u.inks = ink + [u.r8(u.state() + 0x87)]                  # (CLIP, Load; CLIP after its press)
    u.pick("\\Bass"), u.head(2), u.head(2), u.head(4)        # (File on a folder: Rename grey; on a file: not)
    u.pick("Sub.clip"), u.head(2), u.tap(270, 144)
    u.uc.mem_write(SCRATCH + 0x7C0, b"Deep\0")
    u.tcall(0x080C42AC, u.kb, SCRATCH + 0x7C0)
    u.tap(285, 201, 10)
    assert u.take() == [("rename", "\\Clips\\Bass\\Sub.clip", "\\Clips\\Bass\\Deep.clip")]
    u.head(0)
    return here


def main():
    t0 = time.time()
    u, ref = Unit(), Unit()
    if "slu_frame" not in u.e.sym:
        check("this build has the .clip / .seq screens", False)
        sys.exit(1)
    u.stock, ref.stock = 0, 1
    stock_view(ref)
    first = [wav_round(x, 3) for x in (u, ref)]
    diff = [i for i, (a, b) in enumerate(zip(*first)) if a != b]
    seen = [ev[0] for l in first[1] for ev in l[-1]]
    check("WAV and MIDI files, the .clip browser never opened: the same as with stock's handlers at every step",
          not diff and len(first[0]) == len(first[1]), [(i, first[0][i], first[1][i]) for i in diff[:1]])
    check("...a round that plays, renames, loads and lists both kinds", {"preview", "wav"} <= set(seen)
          and "tune.mid" in first[1][-1][3], (seen, first[1][-1][3]))
    left = [clip_round(x) for x in (u, ref)]
    again = [wav_round(x, 2) for x in (u, ref)]
    diff = [i for i, (a, b) in enumerate(zip(*again)) if a != b]
    check("CLIP keeps the colour of a pressed button as its neighbour Load does", u.inks[0] != u.inks[1] == u.inks[2], u.inks)
    check("the same after a round in the .clip browser: folder, choice, Play as left, every picture",
          left[0] == left[1] and not diff and len(again[0]) == len(again[1]), (left, [(i, again[0][i], again[1][i]) for i in diff[:1]]))

    # ---- a .clip name left on the list when the WAV browser comes
    u.record(1, 3), clip(u)
    u.pick("Deep.clip")
    u.head(0)
    u.uc.mem_write(T.APP + 0xE990, b"*.wav\0")
    names = u.names()
    u.take()
    u.uc.mem_write(SCRATCH + 0x700, struct.pack("<HHIHHH10x", 2, 0, 0x080CFBA4, 0, 0, 0x13))
    u.tcall(u.r32(u.r32(u.bv) + 0x30) & ~1, u.bv, SCRATCH + 0x700)
    check("Load while the list is still the .clip files': no sample load", "Deep.clip" in names
          and not [e for e in u.take() if e[0] == "wav"], names)

    # ---- the cost of nothing
    count = [0]
    at = u.e.sym["slu_frame"] & ~1
    st = u.state()
    u.uc.hook_add(UC_HOOK_CODE, lambda *a: count.__setitem__(0, count[0] + 1), begin=at, end=at + 0x7F)
    u.uc.ctl_flush_tb()
    u.goto(2)
    u.steps(4)
    count[0] = 0
    u.steps(20)
    check("nothing under way: slu_frame at most 8 instructions a frame", st and 0 < count[0] <= 8 * 20, count[0] / 20)

    # ---- bank 2 erased
    b = Unit(b2live=False)
    ran = []
    b.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, d: ran.append(a) if len(ran) < 5 else None, begin=0x08100000, end=0x081FFFFF)
    b.uc.ctl_flush_tb()
    b.goto(0x2C)
    blank = b.gui + GRID + 0x3D5C + 0x214                     # stock's first button, over its UNDO, CLR and OFF
    grid = ([b.label(b.gui + GRID + 0x3D5C + o) for o in (0x214, 0xD4, 0x174, 0x34)], {b.r32(b.gui + GRID + 0x1B08 + r * 0x610 + c * 0x184) for r in range(4) for c in range(4)})
    b.on(blank, 6)
    grid += (b.screen(),)
    b.record(3, 3)
    labels = sorted(b.label(k) for k in b.kids(b.gui + REC + 0x34))
    b.on(b.gui + REC + 0x97C, 10)
    vt = b.r32(b.bv)
    br = (b.r32(vt + 0x30), b.r32(vt + 0x34), b.screen())
    b.pick("loop000.wav"), b.head(4, 10)
    b.tap(60, 201, 3)
    pops = [b.r32(b.gui + o) for o in (WAVE + 0x23FC, PADEDIT + 0xE3BC)]
    nine = [b.label(k) for k in b.kids(b.gui + WAVE + 0x23FC)]
    check("bank 2 erased: the browser's handlers, both Mode lists and every grid cell are stock's; the grid's buttons "
          "are stock's, the blank one does nothing; nine modes, no CLIP; not one instruction of bank 2",
          grid == (["", "UNDO", "CLR", "OFF"], {0x080F1698}, 0x2C) and not {"CLIP", "SAVE"} & set(labels) and br == STOCK + (8,)
          and pops == [0x080F1458] * 2 and len(nine) == 9 and "SAVE" not in nine and not ran,
          (grid, labels, [hex(x) for x in br], [hex(x) for x in pops], nine, [hex(x) for x in ran]))
    bad = [x.s.b.crashes for x in (u, ref, b) if x.s.b.crashes]
    check("no crash in any of it", not bad, bad)
    print(f"\n{T.fails} failure(s)  [{time.time() - t0:.0f} s]")
    sys.exit(1 if T.fails else 0)


if __name__ == "__main__":
    main()
