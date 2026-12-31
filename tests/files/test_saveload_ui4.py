"""The .clip / .seq screens (saveload_ui.c), fourth part: what only shows with the real engine, the card's DMA and the
transport running. The rig is test_saveload_ui3.py's (nothing answered by the test, stock's FatFs on a card in memory).
Checked:
 - .seq files whose patterns start at every offset from a word, over 1 KB each: the card's transfers go to whole words (a
   card's DMA drops the two low bits: cardrig.py does too), each file lands whole; stopped, one LOAD after the other: the
   Sequence Grid each time, never "Busy";
 - a bad file: the message is on the glass, on the browser and on the Pads screen, not only in memory;
 - "<-" while a .clip is read: the Record page gives way to the pad's Waveform screen once the clip is on the pad; a
   Record page that is recording, and another pad's, stay;
 - CLIP with no card, Load, File and "^" pressed on the empty list: the next SAVE still goes where the last one went;
 - WAITING while the loop runs, in both grid orders, the cell named or not: every pixel of it at every moment, stock's
   progress bar and letter untouched.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct
import time

import seqrig as Q
import test_saveload_ui as T
from test_saveload_ui import APP, GRID, GRID_LOAD, H, REC, SCRATCH, W, WAV, WAVE, check, clip
from test_saveload_ui3 import Real

ENG = 0x2400A9C0
NOTES = [Q.note(i % 32, chan=0x100 | (i * 5 % 9), v2=0) for i in range(48)]
LONG = Q.doc([Q.lay(dict(notestepcount=32), NOTES) for _ in range(4)])
# the pads on every row of dots, every other column: the strip's rows light up as it plays, and go dark again
PLAYS = Q.doc([Q.lay(dict(notestepcount=16), [Q.note(i, chan=0x100 | k) for i in range(0, 16, 2) for k in range(9)])])
OTHER = Q.doc([Q.lay(dict(notestepcount=16), [Q.note(i, chan=0x100) for i in range(0, 16, 2)])])


class Unit4(Real):
    frames = 0

    def steps(self, n=4):
        self.frames += n
        super().steps(n)

    def notes(self, row, col):
        """the cell's four patterns in the app: their notes, without the ids"""
        out = []
        for l in range(4):
            lst = self.seqstore(row, col) + 0x2C * l + 0x18
            pool, h, n = self.r32(self.r32(lst + 16)), self.r32(lst), self.r32(lst + 4)
            for k in range(n):
                i = struct.unpack("<H", self.uc.mem_read(h + 2 * k, 2))[0] & 0x3FFF
                b = bytes(self.uc.mem_read(pool + 0x18 * i, 0x18))
                out.append((l, b[:12] + b[16:]))
        return sorted(out)

    def cell_at(self, row, col):
        return self.gui + GRID + 0x34 + row * 0x680 + col * 0x1A0

    def answered(self, n=600):
        """the request's end: another screen than the browser, or a message that is not "Loading..." """
        self.until(lambda: self.screen() != 8 or self.lines() not in (None, ["Loading..."]), n)
        self.steps(3)
        return self.screen(), self.lines()

    def seq_load(self, row, col, name, chosen=False):
        """the grid's LOAD for that cell (chosen: it is; a tap would switch a playing one off)"""
        self.goto(0x2C)
        if not chosen:
            self.on(self.cell_at(row, col))
        self.on(self.gui + GRID_LOAD, 20)
        if self.screen() != 8:
            return self.screen(), self.lines()
        self.pick(name)
        self.head(4, 2)
        return self.answered()

    def msg_pixels(self):
        """(pixels of the message's box on the glass, of its letters, the box's)"""
        ui = self.state() + 0x300
        box = next((k for k in self.kids(self.view()) if ui <= k < ui + 0x400), 0)
        if not box:
            return 0, 0, 0
        x, y, w, h = self.rect(box)
        px = [self.lcd[1][r * W + c] for r in range(H - y - h, H - y) for c in range(x, x + w)]
        return sum(p != 0 for p in px), sum(p == 15 for p in px), w * h

    def play(self, on, cells=()):
        e, eng = self.e, self.r32(ENG + 0x9A74)
        e.stubs.pop(Q.TRANSPORT_STOP, None)
        self.uc.ctl_flush_tb()
        for r, c in cells:
            self.tcall(0x08093ECC, self.seqstore(r, c), 0xBE, 1)
            self.tcall(0x0804C59C, ENG, 0x10000 | r << 8 | c, 0xBE, 1)
        if on:
            self.uc.mem_write(eng + 0x128D4, b"\0")
        assert self.s.call(0x08051EB8 if on else 0x08052010, eng, on="audio")[0]
        self.steps(1)
        e.stub(Q.TRANSPORT_STOP)
        self.uc.ctl_flush_tb()
        assert self.r8(eng + 0x38) == int(on)

    def keyboard(self, text):
        self.uc.mem_write(SCRATCH + 0x7C0, text.encode() + b"\0")
        self.tcall(0x080C42AC, self.kb, SCRATCH + 0x7C0)
        self.steps(1)

    def save(self, name):
        """the Waveform screen's SAVE under that name"""
        self.tap(60, 201, 3)
        self.on(self.gui + WAVE + 0x23FC + 0x34 + 9 * 0xA0)
        self.keyboard(name)
        self.tap(285, 201, 2)
        self.until(lambda: (self.lines() or [""])[0][:3] in ("Sav", "Not", "Bus") and self.lines() != ["Saving..."])
        r = self.lines()
        self.tap(300, 5, 3)
        return r

    def file_of(self, r, c):
        return self.cstr(self.s.call(0x080460BA, self.store(r, c) + 0x18)[1])


def waiting(u, name, top):
    """cell (1, 0) plays PLAYS; OTHER is loaded onto it: the strip, sampled as the loop runs"""
    ov = u.gui + GRID + 0x1B08 + 0x610
    x, y, w, h = u.rect(u.cell_at(1, 0))
    rows = range(H - y - h, H - y)
    cell = lambda layer: [u.lcd[layer][r * W + x:r * W + x + w] for r in rows]  # noqa: E731
    u.goto(0x2C)
    u.play(True, [(1, 0)])
    over = []
    for _ in range(16):
        u.steps(17)
        over.append(cell(1))
    # stock's bar and letter: the rows never empty in the popups' layer
    held = [i for i in range(h) if all(any(o[i]) for o in over)]
    r = u.seq_load(1, 0, "Other.seq", chosen=True)
    vt = u.r32(ov)
    marked, look = vt != 0x080F1698, []
    for v in (0x080F1698, vt):                                # the cell without the mark, then with it again
        u.uc.mem_write(ov, struct.pack("<I", v))
        u.uc.mem_write(u.gui + 0x2B8, b"\1\1")
        u.steps(3)
        look.append(cell(0))
    plain, base = look
    shots = []
    diff = [i for i in range(h) if base[i] != plain[i]]
    while u.r32(ov) != 0x080F1698 and len(shots) < 60:
        shots.append((cell(0), cell(1)))
        u.steps(25)
    landed = u.r32(ov) == 0x080F1698
    u.play(False)
    u.steps(4)
    if not diff or not marked:
        return False, ("no mark", r, marked, diff)
    a, b = diff[0], diff[-1] + 1
    cols = [c for c in range(w) if any(base[i][c] != plain[i][c] for i in range(a, b))]
    strip = lambda s: [row[cols[0]:cols[-1] + 1] for row in s[a:b]]  # noqa: E731
    ink = sum(p == 2 for row in strip(base) for p in row)
    lit = sum(any(any(row) for row in strip(o)) for o in over)
    clean = [strip(o) == strip(base) and not any(any(row) for row in strip(p)) for o, p in shots]
    bars = [any(p[i]) for _, p in shots for i in held]
    ok = (r == (0x2C, None) and landed and len(shots) >= 4 and all(clean) and all(bars) and {p for row in strip(base) for p in row} == {2, 5}
          and ink > 70 and lit and held and not set(held) & set(range(a, b)) and b - a == 12
          and 2 < cols[0] and cols[-1] < w - 3 and 2 < a and b < h - 2)
    return ok, (name, top, r, landed, "clean", clean, "bars", [(k, i) for k, (_, p) in enumerate(shots) for i in held if not any(p[i])][:12], "ink", ink, "lit before", lit, "bar rows", held, "strip", (a, b), cols[:1] + cols[-1:])


def main():
    t0 = time.time()
    files = {"\\Loops\\loop.wav": WAV, "\\Clips\\bad.clip": b"<xml>" * 300, "\\Sequences\\Plays.seq": PLAYS, "\\Sequences\\Other.seq": OTHER}
    for k in range(4):
        files["\\Sequences\\L%d.seq" % k] = LONG.replace(b"<document>", b" " * k + b"<document>")
    u = Unit4(files)
    if "slu_frame" not in u.e.sym:
        check("this build has the .clip / .seq screens", False)
        sys.exit(1)

    # ---- the card's words, one LOAD after the other
    u.card.bad.clear()
    got = [u.seq_load(k, 1, "L%d.seq" % k) for k in range(4)]
    bad = list(u.card.bad)
    have = [u.notes(k, 1) for k in range(4)]
    check("4 .seq files, their patterns at every offset from a word: every transfer to a word's address, all 192 notes of each "
          "in its cell", not bad and len(have[0]) == 192 and all(x == have[0] for x in have), (bad[:4], [len(x) for x in have]))
    check("... stopped, one after the other: the Sequence Grid each time, no message", got == [(0x2C, None)] * 4, got)

    # ---- the messages are seen
    u.record(0, 0), clip(u), u.steps(20)
    u.pick("bad.clip")
    u.uc.mem_write(u.gui + 0x2B9, b"\1")
    u.steps(2)
    before = u.lcd[1]
    u.head(4, 2)
    said, px = u.answered(), u.msg_pixels()
    check("a file that is not one: its message on the browser's glass, the whole box and its letters", said == (8, ["Not a valid .clip", "file"])
          and px[0] > 0.9 * px[2] > 0 and px[1] > 300, (said, px))
    u.ms += 2100
    u.steps(3)
    check("... and off it after its time", u.lines() is None and u.lcd[1] == before, sum(a != b for a, b in zip(u.lcd[1], before)))
    u.head(4, 0), u.key(7)                                    # Load, then BACK at once: the Pads screen
    u.until(lambda: u.lines() not in (None, ["Loading..."]))
    u.steps(3)
    said, px = (u.screen(), u.lines()), u.msg_pixels()
    check("... on the Pads screen, left for it meanwhile: the same", said == (2, ["Not a valid .clip", "file"])
          and px[0] > 0.9 * px[2] > 0 and px[1] > 300, (said, px))
    u.tap(300, 5, 3)

    # ---- "<-" while a clip is read
    u.record(0, 0), u.on(u.gui + REC + 0x97C, 20)
    u.pick("\\Loops"), u.head(4, 20)
    u.pick("loop.wav"), u.head(4, 40)
    saved = u.save("One")

    def back(pad, then=lambda: None, each=lambda: None):
        """Load One.clip on the pad, "<-" at once -> the screen then, the one once the clip is on the pad"""
        u.record(*pad), clip(u), u.steps(20)
        u.pick("One.clip")
        held = u.e.sym["sl_fileop"] & ~1                       # the disk task finds the card slow
        u.e.stubs[held] = lambda: u.e.ret(1)
        u.uc.ctl_flush_tb()
        u.head(4, 2), u.head(0, 4)
        was = u.screen()
        then()
        del u.e.stubs[held]
        u.uc.ctl_flush_tb()
        u.until(lambda: each() or u.file_of(*pad) == "\\Loops\\loop.wav" and not u.s.call(u.e.sym["sl_busy"])[1]
                and not u.s.call(u.e.sym["sl_waiting"], 0, pad[0] << 4 | pad[1])[1])
        u.steps(8)
        return was, u.screen(), u.file_of(*pad)
    got = back((2, 0))
    check("\"<-\" while the clip is read: the Record page, then the pad's Waveform screen when it is on the pad",
          saved == ["Saved: One.clip"] and got == (4, 6, "\\Loops\\loop.wav"), (saved, got))
    runs = (APP + 0x8A88 + 2 * 0x78 + 0x18 + 0xB, u.gui + REC + 0xA24)      # the pad's record, and the view's copy of it

    def recording(on=b"\1"):
        for a in runs:
            u.uc.mem_write(a, on)
    got = back((2, 1), each=recording)
    recording(b"\0")
    check("... a Record page that is recording stays", got[:2] == (4, 4), got)
    got = back((2, 2), lambda: u.record(3, 3))
    check("... another pad's Record page stays", got[:2] == (4, 4), got)

    # ---- the mark while the loop runs
    while u.frames < 1300:                                    # (the rig's card "change" stops the transport once, about 1100
        u.steps(20)                                           # frames after the start)
    r = u.seq_load(1, 0, "Plays.seq")
    ok, why = waiting(u, "", 1)
    check("WAITING while the loop runs: whole at every moment, the bar and the letter under it too", r == (0x2C, None) and ok, why)
    u.seq_load(1, 0, "Plays.seq")
    u.uc.mem_write(SCRATCH + 0x7F0, b"Bassline\0")
    u.s.call(u.e.sym["name_set"], u.seqstore(1, 0), SCRATCH + 0x7F0)
    u.s.setting(APP + 0x8C90, 0x196, 0)                       # Clips Order: Bottom to top
    u.steps(3)
    ok, why = waiting(u, "Bassline", 0)
    check("... a named cell, the grid's other order: the same", ok, why)

    # ---- no card
    u.steps(10)
    u.card.out = True
    u.record(3, 0), clip(u), u.steps(30)
    seen = (u.screen(), u.names())
    for k in (4, 2, 2, 1, 4):
        u.head(k, 6)
    u.head(0)
    u.card.out = False
    u.steps(10)
    u.pad(0, 0), u.goto(6), u.steps(10)
    said = u.save("Four")
    check("CLIP with no card, every button pressed on the empty list, the card back: SAVE goes on in \\Clips", seen == (8, [])
          and said == ["Saved: Four.clip"] and "Four.clip" in u.names_on_card("\\Clips"), (seen, said, sorted(u.card.tree())))
    check("no crash or wild access, the card whole", not u.s.b.crashes and not u.s.b.wild and not u.card.bad and u.card.check(),
          (u.s.b.crashes, u.s.b.wild[:3], u.card.bad[:3]))
    print(f"\n{T.fails} failure(s)  [{time.time() - t0:.0f} s]")
    sys.exit(1 if T.fails else 0)


if __name__ == "__main__":
    main()
