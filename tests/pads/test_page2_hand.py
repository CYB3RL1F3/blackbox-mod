"""How soon a hand on Main+ is heard (page2.c, padfx.c): in screen frames, from the message to the number the audio task reads.
- a knob by its encoder: one frame; the delay's Mode and its Time too;
- an Amount on the MOD page: a frame after it is the pad's, at most. The pads are read in turn, one a frame: the one the
  screen shows does not wait for its turn there either."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from page2rig import *

u = Unit(mods=[("pfcutoff", "velocity", 0, -500)])
J3_PF, PAD, HEAD = cvalue("J3_PF", "padfx.h"), cvalue("sizeof(struct pf_pad)", "padfx.h"), cvalue("offsetof(struct pf, p)", "padfx.h")
PAR, BASE = cvalue("offsetof(struct pf_pad, par)", "padfx.h"), cvalue("offsetof(struct pf_pad, base)", "padfx.h")
ORDER = [0x0EB, 0x0EC, 0x0ED, 0x0EE, 0x182, 0x183, 0x194, 0x17D, 0x184]         # struct pf's order
RES, CUTOFF, HOW, MOD = 2, 0, 7, 0x13           # (knobs; the first four have the encoder of their number)
AMOUNT = u.gui + MV + 0x5B0 + 0xE8 + 0x328      # the MOD page's Amount 1
real = lambda a: struct.unpack("<f", u.uc.mem_read(a, 4))[0]


def frames(read, n=30):
    """how many frames until each of `read` is another"""
    was, at = [r() for r, _ in read], [None] * len(read)
    read[0][1]()
    for k in range(1, n):
        u.steps(1)
        for i, (r, _) in enumerate(read):
            if at[i] is None and r() != was[i]:
                at[i] = k
        if None not in at:
            break
    return at


for kind in ("sample", "clip", "wavetable"):
    r, c = KINDS[kind][:2]
    u.s.pad_msg(0x42, r, c, 60, 100)
    u.show(kind, 0, 1)
    at = (u.r32(u.j3 + J3_PF) & ~1) + HEAD + PAD * (4 * r + c)
    u.on(u.knob(RES))
    got = []
    for n in range(12):
        got += frames([(lambda: real(at + BASE + 12), lambda: u.turn(RES, 60 if n & 1 else -60))])
        u.steps(n % 5)
    check(f"{kind}: a knob of Main+ is the sound's in one frame, 12 turns", got == [1] * 12, got)
    u.on(u.knob(HOW))
    while not is_free(u.vals()[HOW]):
        u.enc(3, -100)
    u.on(u.knob(AT_TIME))
    got = []
    for n in range(12):
        got += frames([(lambda: real(at + BASE + 8 * ORDER.index(TIME_ID) + 4), lambda: u.turn(0, 90 if n & 1 else -90))])
        u.steps(n % 5)
    u.on(u.knob(HOW))
    for n in range(6):
        got += frames([(lambda: real(at + BASE + 8 * ORDER.index(IDS2[HOW]) + 4), lambda: u.turn(3, -1000 if n & 1 else 1000))])
        u.steps(n % 5)
    check(f"{kind}: the delay's Time, 12 turns, and its Mode, 6: in one frame too", got == [1] * 18, got)
    u.on(u.knob(CUTOFF))
    u.key(0xC)
    u.on(AMOUNT, 3)
    got = []
    for n in range(12):
        got.append(frames([(lambda: u.slots()[0xEB, 0][1], lambda: u.turn(1, 90 if n & 1 else -90)), (lambda: real(at + PAR + 12), None)]))
        u.steps(n % 5)
    check(f"{kind}: an Amount of its MOD page is the sound's a frame after it is the pad's, at most, 12 turns",
          u.scr() == MOD and all(None not in g and 0 <= g[1] - g[0] <= 1 and g[0] <= 2 for g in got), got)
    u.key(7)
check("no crash", not u.s.b.crashes, u.s.b.crashes)
done()
