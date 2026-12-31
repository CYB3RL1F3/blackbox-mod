"""CYBER2.11, FILE on the pages of FX 1 .. 4: one FX saved / loaded as a file, by the fingers, the encoders and the keys alone
(fxout.c, munchi.cpp: the header; saveload_ui.c: its menu and the messages). The rig is test_saveload_ui3.py's: the
firmware booted, stock's FatFs and an exFAT card in memory, the picture as the LCD gets it.
  header   FILE in the cell left of OUT, on the knobs' page and the OUT page of the four; nowhere else (the Compressor, a Master FX, a
           pad's insert, the FX grid, XY, EQ), and not without bank 2; under the knobs the picture is black, as in 2.10
  menu     "FX 1: Delay" over SAVE, LOAD, UNDO (grey: nothing to undo); a touch elsewhere, FILE again, BACK and another page close it,
           the picture as it was; no knob moves under it, and they move again after it
  rounds   SAVE to the card, LOAD of this FX's own files, UNDO, each back on the page it came from with the knobs drawn as they are
           now; FX 3 / FX 4 stay the grid's page; a name that is taken; a broken file; no card
  kinds    a file of another Type and its UNDO: the page as if opened anew
  "..."    of the FX grid: a pad's sends, as in 2.10
Not here: what a file holds and what a load does (test_fxfile.py, test_fxfile_bad.py), the sound (test_fxfile_snd.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import contextlib
import io
import multiprocessing
import struct
import time
import traceback

import test_saveload_ui as T
from test_saveload_ui import APP, SCRATCH, WAV, Unit, check
from test_saveload_ui3 import Real

T0 = time.time()
FXGRID, KNOBS = 0x6BD40, 0x36910                          # in the GUI: the FX grid, the knob page (and its header's cells in it)
FILE, OUT, HEAD = 0x110, 0x70, 0x3AC
CELLS, HEADS = (0x300, 0x310, 0x330, 0x340), (("DLY", "DLY OUT"), ("RVB", "RVB OUT"), ("CRUSHER", "CRSH OUT"), ("FLANGER", "FLNG OUT"))
KINDS = ["Delay", "Plate", "Crusher", "Flanger"]
MASTER_UI, NO_FIGURE = 0x38800B1C, [y * 320 + x for y in range(5, 13) for x in range(270, 320)]    # (the title bar's memory figure)
MENU = ["SAVE", "LOAD", "UNDO"]


class Page:
    def __init__(self, u):
        self.u, self.grid = u, u.gui + FXGRID

    def fx_key(self):
        u = self.u
        u.goto(u.tcall(u.e.sym["fx34_next"], u.screen()))

    def open(self, k, out=0):
        """FX k's page by its cell and INFO; its OUT page by OUT"""
        u = self.u
        u.goto(2)
        for _ in range(1 + (k > 1)):
            self.fx_key()
        u.on(self.grid + (0x1BD4 if k & 1 else 0x1A34))
        u.key(0xC)
        if (self.head() == HEADS[k][1]) != bool(out):         # (the Pads key left it on its OUT page: it is still there, as in 2.10)
            u.on(u.view() + OUT)
        assert self.at(k, out), (hex(u.screen()), self.head())

    def head(self):
        return self.u.label(self.u.view() + HEAD)

    def at(self, k, out=0):
        u = self.u
        return u.screen() == 0x23 and u.view() == u.gui + KNOBS and u.r32(u.view() + 0x367C) & 0xFFFF == CELLS[k] and self.head() == HEADS[k][out]

    def tab(self, off):
        a = self.u.view() + off
        return self.u.rect(a), self.u.r32(a + 0x14), self.u.label(a)

    def file(self, n=5):
        self.u.on(self.u.view() + FILE, n)

    def pic(self):
        """the picture, without the memory figure (stock's button writes in 0xffffff once it was touched, in 0xfcfcfc before: the same)"""
        self.u.steps(3)
        b = bytearray(self.u.glass().replace(b"\x0f", b"\x03"))
        for i in NO_FIGURE:
            b[i] = 0
        return bytes(b)

    def enc(self, i, d):
        """encoder i turned by d counts, as its driver puts it in the events' ring"""
        u, ring = self.u, 0x2400A9C0
        k = u.r32(ring + 0xA67C)
        u.uc.mem_write(ring + 0x9A78 + (k & 0x7F) * 0x18, struct.pack("<HHIHHhHhH4x", 0x32, 0, 0x080CFBA4, 0, 0, i, 0, d, 0))
        u.uc.mem_write(ring + 0xA67C, struct.pack("<I", k + 1))
        u.steps(3)

    def knobs(self):
        u, r = self.u, []
        for row in (0, 1, 2, 3, 4):
            a = APP + 0x2FC0 + 0x18 * row
            r.append(bytes(u.uc.mem_read(u.r32(a + 4), 8 * (u.r32(a + 0xA) & 0xFFFF))))
        return r

    def set(self, k, i, v):
        """a knob's setting, as the page sends it"""
        u = self.u
        u.uc.mem_write(SCRATCH + 0x780, struct.pack("<IH", 0x080CFBA4, CELLS[k]))
        u.tcall(0x0809FA50, APP, SCRATCH + 0x780, i, v)
        u.steps(2)

    def said(self):
        u = self.u
        u.until(lambda: (u.lines() or [""])[0].startswith(("Saved", "Not", "Busy")) or "CANCEL" in u.buttons())
        return u.lines()

    def save(self):
        """from the menu: the keyboard's proposal, Enter -> (the proposal, the message)"""
        u = self.u
        self.file()
        u.answer("SAVE")
        name = u.cstr(u.kb + 0x31, 32) if u.screen() == 0x10 else None
        u.tap(285, 201, 2)
        return name, self.said()

    def load(self, what):
        u = self.u
        self.file()
        u.answer("LOAD", 20)
        seen = u.names() if u.screen() == 8 else None
        u.pick(what), u.head(4, 2)
        u.until(lambda: u.screen() != 8 or u.lines() not in (None, ["Loading..."]))
        u.steps(4)
        return seen


def whole(u):
    """the menu on the glass: its box in the popups' layer, its letters and its buttons in it"""
    box = [k for k in u.kids(u.view()) if u.rect(k) == (0, 0, 320, 240) and u.buttons()][-1:]
    b = [u.rect(k) for k in u.buttons().values()]
    if not box or not b:
        return False
    x0, x1, y0, y1 = 4, 316, min(r[1] for r in b) - 2, 126
    px = [u.lcd[1][(240 - y) * 320 + x] for y in range(y0 + 1, y1 + 1) for x in range(x0, x1)]
    return sum(p != 0 for p in px) > 0.95 * len(px) and sum(p in (3, 15) for p in px) > 8 * sum(map(len, u.lines() + ["SAVELOAD"]))


def lit(u, text="UNDO"):
    return bool(u.r8(u.buttons()[text] + 0x9C))


def booted():
    u = Real({"\\Loops\\a.wav": WAV, "\\FX\\Other.fx2": b"", "\\FX\\Broken.fx1": b"<document>", "\\FX\\note.txt": b"x"})
    T.wav_on(u, 0, 0, "Loops\\a.wav")
    return u, Page(u)


def sound(u):
    check("no crash, no wild access, the card's transfers as its DMA can take them", not u.s.b.crashes and not u.s.b.wild and not u.card.bad,
          (u.s.b.crashes, u.s.b.wild[:3], u.card.bad[:3]))


def header():
    """the header, the menu, the ways out of it; where it is not"""
    u, p = booted()
    want, bad, menus, ways, enc = ((39, 182, 92, 38), 0x7E02, "FILE"), [], [], [], []
    for k in range(4):
        for out in (0, 1):
            p.open(k, out)
            pic = p.pic()
            cell = {c for y in range(20, 58) for c in pic[y * 320 + 41:y * 320 + 130]}, {c for y in range(20, 58) for c in pic[y * 320 + 134:y * 320 + 223]}
            if p.tab(FILE) != want or p.tab(OUT) != ((132, 182, 93, 38), 0x7E01, "FX" if out else "OUT") or cell[0] != cell[1] or any(pic[200 * 320:]):
                bad.append((HEADS[k][out], p.tab(FILE), p.tab(OUT), cell, sum(map(bool, pic[200 * 320:]))))
            p.file()
            b = u.buttons()
            got = u.lines(), sorted(b, key=lambda t: u.rect(b[t])), [lit(u, t) for t in MENU] if b else None
            if got != ([f"FX {k + 1}: {KINDS[k]}"], MENU, [True, True, False]) or not whole(u) or not p.at(k, out):
                menus.append((HEADS[k][out], got))
            was = p.knobs()
            for i in range(4):
                p.enc(i, 4000), p.enc(i, -2400)
            if p.knobs() != was or not u.lines():
                enc.append((HEADS[k][out], "moved under the menu"))
            for way in ("FILE", "OUT's place", "its text", "above"):
                if not u.lines():
                    p.file()
                up = u.lines()
                if way == "FILE":
                    p.file()
                else:
                    u.tap(*{"OUT's place": (180, 200), "its text": (160, 108), "above": (300, 235)}[way], 4)
                if not up or u.lines() or not p.at(k, out) or p.pic() != pic:
                    ways.append((HEADS[k][out], way, up, u.lines(), p.head(), p.pic() == pic))
            p.enc(1, 1200)
            if p.knobs() == was:
                enc.append((HEADS[k][out], "stuck after it"))
            p.enc(1, -1200)
            p.file()
            u.key(7)
            if u.lines() or u.screen() != 0x30 or u.r32(p.grid + 0x1A34 + 0x38) & 0xFFFF != (0x330 if k > 1 else 0x300):
                ways.append((HEADS[k][out], "BACK", u.lines(), hex(u.screen())))
    p.open(0), p.file(), u.goto(2)
    if u.lines():
        ways.append(("DLY", "another page"))
    check("the four FX, their knobs and their OUT page: FILE in the cell left of OUT, drawn in the same colours, OUT as it was; nothing "
          "under the knobs", not bad, bad)
    check("FILE: the FX's number and Type, SAVE, LOAD, UNDO in this order, UNDO grey", not menus, menus)
    check("a touch on FILE again, on OUT's place, on the text, above it: closed, the page and its picture as before; BACK: closed, the "
          "grid's page this FX is on; another page: closed", not ways, ways)
    check("the encoders move no knob under the menu, and do again once it is closed", not enc, enc)

    # ---- where it is not
    def other(ref, ui):
        """a knob page that is not an FX's, as open_page and insert_info open it (master.c)"""
        keep = bytes(u.uc.mem_read(APP + 0x28, 2))
        u.uc.mem_write(MASTER_UI, struct.pack("<BBH", *ui))
        u.uc.mem_write(APP + 0x28, struct.pack("<H", ref))
        u.tcall(0x0809EAEC, APP, 0x23, 0, 0)
        u.uc.mem_write(APP + 0x28, keep)
        u.steps(4)
        r = p.head(), p.tab(FILE)[1:], p.tab(OUT)[1:]
        p.file()
        return r + (u.lines(), u.screen())
    p.open(0)
    got = [other(0x40, (0, 1, 0)), other(0x40, (1, 1, 0)), other(0, (3, 1, 0))]
    u.uc.mem_write(MASTER_UI, bytes(4))
    check("the Compressor, a Master FX, a pad's insert: that cell empty as in 2.10, a touch there does nothing",
          [g[1:] for g in got] == [((0, ""), (0, ""), None, 0x23)] * 3 and [g[0] for g in got[:2]] == ["Comp", "MFX"], got)
    p.open(1)
    back, got = p.tab(FILE) == want, []

    def words(w, depth=0):
        return {u.label(w)} | {t for c in u.kids(w) if depth < 3 for t in words(c, depth + 1)}
    u.goto(2)
    for _ in range(4):
        p.fx_key()
        got.append((u.screen(), "FILE" in words(u.view())))
    check("FX 2 after them: FILE is there; the FX grid's two pages, XY and EQ: none", back and got == [(0x30, False), (0x30, False), (0x37, False), (0x36, False)],
          (back, got))
    u.goto(2), p.fx_key()
    u.on(p.grid + 0x26F0)
    none = u.screen(), u.lines()
    u.on(p.grid + 0x34), u.on(p.grid + 0x26F0, 8)
    check("the grid's \"...\": nothing with no pad picked, its send's MOD page with one, as in 2.10", none == (0x30, None) and u.screen() == 0x13,
          (none, hex(u.screen())))

    sound(u)


def rounds():
    """SAVE, LOAD, UNDO; what goes wrong"""
    u, p = booted()
    on_card = lambda: u.names_on_card("\\FX")  # noqa: E731
    bad, ids = [], (0x38, 0x37, 0x166, 0x16A)
    for k, (i, a, b) in enumerate(zip(ids, (650, 333, 5, 7), (100, 900, 9, 2))):
        for out in (0, 1):
            p.set(k, i, a), p.set(k, 0x149, 3000)
            p.open(k, out)
            pic, saved = p.pic(), p.knobs()
            r = p.save()
            name = f"{KINDS[k]}{' 2' if out else ''}.fx{k + 1}"
            if out:                                       # (the name is taken: it asks)
                asked = u.lines(), sorted(u.buttons())
                u.answer("KEEP BOTH", 2)
                r = r[0], p.said()
                if asked != ([f"{KINDS[k]}.fx{k + 1}", "exists already"], ["CANCEL", "KEEP BOTH", "REPLACE"]):
                    bad.append((HEADS[k][out], "asked", asked))
            if r != (KINDS[k], [f"Saved: {name}"]) or not p.at(k, out) or name not in on_card():
                bad.append((HEADS[k][out], "SAVE", r, p.head(), on_card()))
            u.tap(300, 235, 3)
            p.set(k, i, b), p.set(k, 0x149, -3000)
            p.open(k, out)
            other_pic, changed = p.pic(), p.knobs()
            seen = p.load(name)
            mine = [f for f in on_card() if f.endswith(f".fx{k + 1}")]
            if seen != mine or p.knobs() != saved or not p.at(k, out) or u.lines() or p.pic() != pic or pic == other_pic:
                bad.append((HEADS[k][out], "LOAD", seen, mine, p.knobs() == saved, p.head(), u.lines(), p.pic() == pic))
            p.file()
            light = lit(u)
            u.answer("UNDO")
            if not light or p.knobs() != changed or not p.at(k, out) or u.lines() or p.pic() != other_pic:
                bad.append((HEADS[k][out], "UNDO", light, p.knobs() == changed, p.head(), u.lines(), p.pic() == other_pic))
            p.file()
            light = lit(u)
            u.answer("UNDO")
            if light or p.knobs() != changed or not p.at(k, out):
                bad.append((HEADS[k][out], "a second UNDO", light, p.knobs() == changed))
            u.tap(300, 235, 3)
        u.key(7)
        if u.screen() != 0x30 or u.r32(p.grid + 0x1A34 + 0x38) & 0xFFFF != (0x330 if k > 1 else 0x300):
            bad.append((HEADS[k][0], "BACK afterwards", hex(u.screen())))
    check("SAVE, LOAD, UNDO on each FX's knobs and OUT page: the Type proposed as the name, a taken one asked for, this FX's files alone in "
          "the list, then the same page again with its picture; UNDO lit once; FX 3 / FX 4 still the grid's page", not bad and u.card.check(), bad[:3])

    # ---- what goes wrong
    p.open(0, 1)
    was = p.knobs()
    p.load("Broken.fx1")
    got = u.screen(), u.lines()
    u.tap(300, 235, 3), u.head(0, 6)
    check("a broken file: said on the list, nothing changed; \"<-\": the page it came from", got == (8, ["Not a valid .fx1", "file"]) and p.knobs() == was
          and p.at(0, 1), (got, p.head()))
    u.card.out = True
    r = p.save()
    u.tap(300, 235, 3)
    here = p.at(0, 1)
    p.file(), u.answer("LOAD", 30)
    empty = u.names()
    u.head(0, 6)
    u.card.out = False
    check("no card: \"Not saved: card error\", an empty list, the page again", r[1] == ["Not saved: card error"] and here and empty == [] and
          p.at(0, 1) and p.knobs() == was, (r, here, empty, p.head()))
    p.file(), u.answer("SAVE")
    u.tap(20, 201, 6)
    check("the keyboard's Cancel: the page, no file", p.at(0, 1) and u.lines() is None and len(on_card()) == 8 + 3, (p.head(), hex(u.screen()), on_card()))
    sound(u)


def kinds():
    """another Type by a file, and back by UNDO: nothing of the controls the page had before stays on the glass"""
    u, p = booted()
    bad = []
    for k, tid, types in ((0, 0x197, (0, 1, 2, 3, 4)), (1, 0x198, (0, 1))):
        files = {}
        for t in types[:2]:
            p.set(k, tid, t), p.open(k)
            files[t] = p.save()[1][0][7:]
            u.tap(300, 235, 3)
        for f, t in [(types[0], t) for t in types[1:]] + [(types[1], types[0])]:
            u.goto(2), p.set(k, tid, f), p.open(k)
            want = p.pic()                                  # the file's own page, opened anew
            u.goto(2), p.set(k, tid, t), p.open(k)
            was = p.pic()
            p.load(files[f])
            got = p.pic()
            p.file(), u.answer("UNDO")
            back = p.pic()
            off = [sum(x != y for x, y in zip(a, b)) for a, b in ((got, want), (back, was))]
            if off != [0, 0] or want == was or not p.at(k):
                bad.append((HEADS[k][0], f"Type {t}, a file of Type {f}", "wrong pixels after LOAD, UNDO", off))
    check("a file of another Type, then UNDO (Delay, Munchi, Relapse, Confetti, Motion; Room, Plate): each time the page as if opened anew",
          not bad, bad)
    sound(u)


def bare():
    """without bank 2"""
    v = Unit(b2live=False)
    got = []
    for off in (0x1A34, 0x1BD4):
        v.goto(0x30)
        v.on(v.gui + FXGRID + off), v.key(0xC)
        a = v.view() + FILE
        r = v.screen(), v.r32(a + 0x14), v.label(a), v.label(v.view() + OUT)
        v.on(a), v.on(v.view() + OUT)
        got.append(r + (v.screen(), v.label(v.view() + OUT), v.label(v.view() + FILE)))
    check("without bank 2: that cell empty and dead, OUT as ever", got == [(0x23, 0, "", "OUT", 0x23, "FX", "")] * 2 and not v.s.b.crashes, (got, v.s.b.crashes))


def part(name):
    """one part in a process of its own -> what it printed, its failures"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            globals()[name]()
        except Exception:
            check(f"{name} ran to its end", False, traceback.format_exc()[-600:])
    return out.getvalue(), T.fails


if __name__ == "__main__":
    fails = 0
    with multiprocessing.get_context("spawn").Pool(3) as pool:
        for text, n in pool.imap(part, ["header", "rounds", "kinds", "bare"]):
            print(text, end="", flush=True)
            fails += n
    print(f"\n{fails} failure(s)  [{time.time() - T0:.0f} s]")
    sys.exit(1 if fails else 0)
