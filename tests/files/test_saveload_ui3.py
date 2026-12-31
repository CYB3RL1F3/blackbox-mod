"""The .clip / .seq screens (saveload_ui.c), third part: one round of each kind with nothing answered by the test. The
screens, the engine side (saveload.c, clipfile.c, seqfile.c), stock's FatFs and an exFAT card in memory (cardrig.py), driven
with fingers only: the rig is test_saveload_ui.py's, its stand-ins for the card's listing and for the engine side left out.
Checked: a pad with a WAV saved from its Mode list and a second time (the question: KEEP BOTH, " 2"; then REPLACE and CANCEL), the messages, the files on the card; CLIP on an
empty pad's Record page lists them, LOAD puts one on the pad and opens its Waveform screen; Rename and Delete on the card;
the WAV gone from the card: the message, the pad empty as before; a project's own files not in either list. A sequence
saved from the roll, loaded on another cell from the grid's LOAD.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import time

import cardrig
import test_saveload_ui as T
from test_saveload_ui import APP, GRID, GRID_LOAD, OK, REC, SCRATCH, WAV, WAVE, Unit, check, clip


class Real(Unit):
    """the card is one, the engine side the build's own"""

    def __init__(self, files):
        super().__init__(engine=False)
        for a in (T.F_OPENDIR, T.F_FINDFIRST, T.F_FINDNEXT, T.F_CLOSEDIR):
            self.e.stubs.pop(a, None)
        self.card = cardrig.RealCard(self.s, files)
        self.uc.ctl_flush_tb()
        self.steps(4)

    def _seen(self, name):                                    # (what Unit does to its own list of files)
        pass

    def until(self, what, n=400):
        for i in range(n):
            if what():
                return i
            self.steps(1)
        return None

    def names_on_card(self, folder):
        return sorted(p[len(folder) + 1:] for p in self.card.tree() if p.startswith(folder + "\\"))


def main():
    t0 = time.time()
    u = Real({"\\Loops\\My.loop.wav": WAV, "\\Loops\\other.wav": WAV})
    e = u.e
    if "slu_frame" not in e.sym:
        check("this build has the .clip / .seq screens", False)
        sys.exit(1)
    pop = u.gui + WAVE + 0x23FC
    name = lambda r, c: u.cstr(u.s.call(0x080460BA, u.store(r, c) + 0x18)[1])
    u.record(0, 0)
    u.on(u.gui + REC + 0x97C, 20)
    u.pick("\\Loops"), u.head(4, 20)
    u.pick("My.loop.wav"), u.head(4, 40)
    said, on_card = [], []

    def save(answer=None):
        ends = lambda: u.until(lambda: (u.lines() or [""])[0].startswith(("Saved", "Not", "Busy")) or u.buttons())
        u.tap(60, 201, 3)
        u.on(pop + 0x34 + 9 * 0xA0)
        u.tap(285, 201, 2)
        ends()
        if answer:
            said.append((u.screen(), u.lines(), sorted(u.buttons())))
            on_card.append(u.names_on_card("\\Clips"))
            u.answer(answer, 2)
            if answer != "CANCEL":
                ends()
        said.append((u.screen(), u.lines()))
        on_card.append(u.names_on_card("\\Clips"))
        u.tap(300, 5, 3)
    save()
    save("KEEP BOTH")
    asked = (6, ["My loop.clip", "exists already"], ["CANCEL", "KEEP BOTH", "REPLACE"])
    one, two = ["My loop.clip"], ["My loop 2.clip", "My loop.clip"]
    check("a pad saved twice from its Mode list: \\Clips made, My loop.clip; the second time it asks, nothing written; KEEP BOTH: "
          "My loop 2.clip beside it, each named on the screen", said == [(6, ["Saved: My loop.clip"]), asked, (6, ["Saved: My loop 2.clip"])]
          and on_card == [one, one, two] and u.card.check(), (said, on_card, list(u.card.tree())))
    said.clear(), on_card.clear()
    st = u.store(0, 0)
    IDS = {}
    for p in range(0x1F4):
        a = u.s.call(0x0808E33C, p, on="gui")[1]
        if a:
            IDS.setdefault(u.cstr(a), p)
    gain = u.s.call(0x08093E9C, st, IDS["gaindb"])[1]
    u.s.setting(st, IDS["gaindb"], gain - 3000)               # (another content than the file's)
    was = dict(u.card.tree())
    save("CANCEL")
    cancelled = dict(u.card.tree()) == was
    save("REPLACE")
    now = u.card.tree()
    check("CANCEL: nothing on the card has changed; REPLACE: the same name with what the pad is now, the other file as it was, "
          "nothing beside them", cancelled and said == [asked, (6, None), asked, (6, ["Saved: My loop.clip"])]
          and on_card == [two] * 4 and now["\\Clips\\My loop.clip"] != was["\\Clips\\My loop.clip"]
          and now["\\Clips\\My loop 2.clip"] == was["\\Clips\\My loop 2.clip"] and u.card.check(), (cancelled, said, on_card))
    u.s.setting(st, IDS["gaindb"], gain)
    was = name(0, 0)

    def load(what):
        u.record(3, 3), clip(u), u.steps(20)
        seen = u.names()
        u.pick(what), u.head(4, 2)
        u.until(lambda: u.screen() != 8 or u.lines() not in (None, ["Loading..."]))
        u.steps(4)
        got = seen, u.screen(), u.lines(), u.drawn()
        if got[1] == 4:                                       # (stock names the pad's next recording on its Record page,
            u.goto(2)                                         # "" again once it is left)
        return got + (name(3, 3),)
    got = load("My loop 2.clip")
    check("CLIP on an empty pad: both files, LOAD: the pad has the clip's WAV, its Waveform screen",
          got == (["My loop 2.clip", "My loop.clip"], 6, None, False, was) and "My.loop.wav" in was, (got, was))
    u.uc.mem_write(SCRATCH + 0x780, b"\0" * 8)
    u.s.call(0x0809DFA0, APP, u_key(u, 3, 3))                 # emptied, as stock's PASTE does it
    u.steps(4)
    u.record(3, 3), clip(u), u.steps(20)
    u.pick("My loop.clip"), u.head(2), u.tap(270, 144)
    u.uc.mem_write(SCRATCH + 0x7C0, b"My loop 2\0")
    u.tcall(0x080C42AC, u.kb, SCRATCH + 0x7C0)
    u.tap(285, 201, 40)
    ren = (u.names_on_card("\\Clips"), u.names(), u.chosen())
    u.pick("My loop 2.clip"), u.head(2), u.tap(270, 100)
    u.on(next(k for k in u.kids(u.bv + 0x20E0) if u.r32(k + 0x14) == 0x125), 40)
    both = ["My loop 2 2.clip", "My loop 2.clip"]
    kept = [".undo1.clipgrp"]                                 # the pad before its .clip, for UNDO (2.11): on the card, in no list
    check("Rename onto a taken name (\" 2\" after it, nothing lost), Delete: on the card and in the list",
          ren == (kept + both, both, both[0]) and u.names_on_card("\\Clips") == kept + both[:1] and u.names() == both[:1] and u.card.check(), (ren, u.names()))
    # the WAV goes: its entry in \Loops marked free, as another device deletes it
    d = u.card.img.d
    k = d.index("My.loop.wav".encode("utf-16le")) // 32 * 32 - 64
    for i in range(3):
        d[k + 32 * i] &= 0x7F
    u.card.mount()
    got = load("My loop 2 2.clip")
    check("its WAV gone from the card: the Record page, the message on it, the pad still empty",
          got[1:] == (4, ["Impossible to load", "My.loop.wav file:", "file not found on device"], True, ""), got)
    u.tap(20, 20, 3)

    # ---- a sequence
    st = u.seqstore(0, 1)
    raw = lambda s: bytes(u.uc.mem_read(s + 0x18, 0x2C))
    u.s.setting(st, 0xB7, 3)                                  # MOD: a setting that is not the empty cell's
    u.seq(0, 1), u.goto(2), u.goto(0x12)
    ed = u.view()
    u.on(ed + 0xE230, 3)
    u.on(ed + 0xE2D0 + 0x34 + 5 * 0xA0)
    u.tap(285, 201, 2)
    u.until(lambda: (u.lines() or [""])[0].startswith(("Saved", "Not", "Busy")))
    said = (u.screen(), u.lines(), u.names_on_card("\\Sequences"))
    u.tap(300, 5, 3)
    check("a sequence saved from the roll: \\Sequences\\Seq 2.seq", said == (0x12, ["Saved: Seq 2.seq"], ["Seq 2.seq"]), said)
    u.goto(0x2C)
    u.on(u.gui + GRID + 0x34 + 2 * 0x680 + 1 * 0x1A0)
    u.on(u.gui + GRID_LOAD, 20)
    seen = u.names()
    u.pick("Seq 2.seq"), u.head(4, 2)
    u.until(lambda: u.screen() != 8 or u.lines() not in (None, ["Loading..."]))
    u.steps(4)
    got = (seen, u.screen(), u.lines(), u.s.call(0x08093E9C, u.seqstore(2, 1), 0xB7)[1])
    check("the grid's LOAD on another cell, stopped: at once, the grid", got == (["Seq 2.seq"], 0x2C, None, 3), got)
    check("the card's transfers as its DMA can take them; no crash", not u.card.bad and not u.s.b.crashes and not u.s.b.wild,
          (u.card.bad[:3], u.s.b.crashes, u.s.b.wild[:3]))
    print(f"\n{T.fails} failure(s)  [{time.time() - t0:.0f} s]")
    sys.exit(1 if T.fails else 0)


def u_key(u, row, col):
    u.pad(row, col)
    return APP + 0x10


if __name__ == "__main__":
    main()
