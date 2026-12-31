"""A pad's name on every screen that shows its sample's name (patches/padcolour.py NAME_SITES -> rename_thunk.S pad_info
-> rename.c pad_info_b2), drawn whole by the firmware under Unicorn.

Stock gets a pad's sample name for a screen through one function, the cell info FUN_0809ad74, at fifteen call sites. The
Pads screen's (0x080b3f3e) went to the pad_info stub already. Eight more show the text: the FX grid's cells (0x080abb8a,
split into two lines of 4 by the same FUN_080a4bbc as the Pads screen's), the Mixer's (0x080b5b88, 4 characters by
FUN_080a4d86), the Waveform screen's header (0x080a5526), and the headers of the pad's other screens (GUI + 0x36910
screens 0x23 / 0x24: 0x080ab992; GUI + 0x2a040: 0x080a72d8, 5 characters; GUI + 0x1b640: 0x080b6762, 5 characters;
GUI + 0x164a0: 0x080a8102; GUI + 0x41150, the step editor: 0x080acc8a). The other six read only its flags or show no
pad (test_rename.py). Seven of the eight now call the same stub: the same text the Pads screen gets, each screen cutting
or splitting it as it does a sample's. The Waveform screen also compares that text with the last it saw (view + 0x46c4)
to see that a new sample came: its call stays stock's, and its header's two labels take the name at their copies
(WAVE_SITES, strncpy 12 / 9 characters: the stub wave_name).

Run real (fwrig.Sim: boot, GUI / disk / audio tasks; the DMA2D at register level): a project with Sample pads loads
through the real loader (WAVs on the emulated card); pads (0,0) and (0,1) get names, (0,2) becomes an empty Wavetable
pad (the Mode list's message), (0,3) and (1,0) stay plain Sample pads. Each screen is opened through stock's set_screen
or the GUI message that opens it, and drawn by the GUI holder's own draw (full and partial pass, pixels compared).
"Stock" below is this image with the eight bl's put back to stock's in emulated flash (the build without this change
differs from this one only there: 12-21, outside the suite).
Checked: bank 2 live, no names: every screen pixel for pixel stock; with names: the FX grid's and the Mixer's 16 cells get
exactly the Pads screen's text (the names, the Wavetable pad's table, the samples' file names), the headers the name
cut as stock cuts the file name, the empty Wavetable pad's Waveform header its table, and every screen differs from
stock; a different sample loaded into a named pad (FUN_080a0cfc, as the browser loads one) with its Waveform screen up:
the screen sees the new sample as stock does (its record the file's name, the same refreshes); bank 2 erased (BBEXTRA.BIN never written), names stored: every screen pixel for pixel stock; nothing crashes.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct
import time

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE

import fwrig
from emu import BASE

t0 = time.time()
APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
STOCK = open(fwrig.STOCK, "rb").read()
IMG = open(fwrig.IMAGE, "rb").read()
NAME_SITES = (0x080ABB8A, 0x080B5B88, 0x080AB992, 0x080A72D8, 0x080B6762, 0x080A8102, 0x080ACC8A)
WAVE_SITES = (0x080A557C, 0x080A559A, 0x080A566C, 0x080A568A)
SITES = NAME_SITES + WAVE_SITES
WAVE_V = 0xF4D0
W, H = 320, 240
DMA2D = 0x52001000
RAM = 0x74000000
SURF, DC, BUF = RAM, RAM + 0x100, RAM + 0x1000
TAG_REF, TAG_MSG = 0x080EAF38, 0x080CFBA4
NAMES = (0x185, 0x187, 0x18A)
WAVS = {"Kick 808.wav": fwrig.wav16(4800, seed=1), "Snare_Tight.wav": fwrig.wav16(4800, seed=2),
        "HatOpen.wav": fwrig.wav16(4800, seed=3)}
PADS = {(0, 0): "Kick 808.wav", (0, 1): "Snare_Tight.wav", (0, 3): "HatOpen.wav", (1, 0): "HatOpen.wav"}
NAMED = {(0, 0): "Bassline", (0, 1): "Big Snare"}
WT_PAD = (0, 2)
PADS_V, FX_V, MIX_V = 0x490, 0x6BD40, 0x3E258
# (key, how it opens, the pad selected, the header label(s) it sets: GUI offset)
SHOTS = [("FX grid", ("scr", 0x30), (0, 0), ()), ("Mixer", ("scr", 0x2E), (0, 0), ()),
         ("Waveform", ("scr", 6), (0, 0), (0xF4D0 + 0x1BA8, 0xF4D0 + 0x1C48)),
         ("Waveform, empty Wavetable pad", ("scr", 6), WT_PAD, (0xF4D0 + 0x1BA8, 0xF4D0 + 0x1C48)),
         ("pad params (screen 0x23)", ("scr", 0x23), (0, 0), (0x36910 + 0x3AC,)),
         ("GUI + 0x2a040 (GUI 0xbc)", ("gui", 0xBC), (0, 0), (0x2A040 + 0x7AC,)),
         ("GUI + 0x1b640 (GUI 0xbb)", ("gui", 0xBB), (0, 0), (0x1B640 + 0x1330,)),
         ("GUI + 0x164a0 (GUI 0xab)", ("gui", 0xAB), (0, 0), (0x164A0 + 0x1388,)),
         ("step editor GUI + 0x41150 (GUI 0xad)", ("gui", 0xAD), (0, 0), (0x41150 + 0x3940,))]
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


def name_words(text):
    b = text.encode()[:12].ljust(12, b"\0")
    return [struct.unpack_from("<I", b, 4 * k)[0] for k in range(3)]


class Unit:
    def __init__(self, b2live):
        s = self.s = fwrig.Sim(fwrig.IMAGE, b2live, dict(WAVS))
        assert s.ok, s.b.crashes
        e, uc = self.e, self.uc = s.e, s.uc
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 3)
        uc.mem_map(RAM, 0x20000)
        ran, one, booted = s.save_project()
        assert ran and one, "savexml"
        s.settle(3)
        assert s.request_load(self.with_samples(booted))[0]
        for k in range(60):
            assert s.step(gui=k % 4 == 0), s.b.crashes
        self.gui = e.r32(0x24002E6C) & 0xFFFFFFFF
        self.ident, self.cells, self.labels = None, {}, {}
        uc.hook_add(UC_HOOK_CODE, lambda *_: setattr(self, "ident", e.r16(e.arg(1) + 4)), begin=0x0809AD74, end=0x0809AD74)
        for fn in (0x080A4BBC, 0x080A4D86):
            uc.hook_add(UC_HOOK_CODE, self._cell, begin=fn, end=fn)
        uc.hook_add(UC_HOOK_CODE, lambda *_: self.labels.__setitem__((e.arg(0) & 0xFFFFFFFF) - self.gui, e.cstr(e.arg(1))),
                    begin=0x080A3DEC, end=0x080A3DEC)
        self.waves = []                                    # the Waveform view's sample set (FUN_080c6078: its refresh)
        uc.hook_add(UC_HOOK_CODE, lambda *_: self.waves.append(((e.arg(0) & 0xFFFFFFFF) - self.gui, e.arg(1))),
                    begin=0x080C6078, end=0x080C6078)

    def _cell(self, uc, a, size, _):
        off = (self.e.arg(0) & 0xFFFFFFFF) - self.gui
        view = next((v for v in (PADS_V, FX_V, MIX_V) if v <= off < v + 0x2E00), None)
        if view is not None and self.ident is not None:
            self.cells[(view, self.ident)] = self.e.cstr(self.e.arg(1))

    @staticmethod
    def with_samples(booted):
        x = booted.decode("utf-8")
        for (r, c), f in PADS.items():
            m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>', x)
            x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\{f}" type="sample">\n'
                                      f'{m.group(1)}<params {m.group(2)}/>')
        return x.encode("utf-8")

    def store(self, r, c):
        self.uc.mem_write(SCRATCH + 0x300, struct.pack("<IHH", TAG_REF, r << 4 | c, 0))
        return self.s.call(0x08098D0C, APP, SCRATCH + 0x300)[1] & 0xFFFFFFFF

    def steps(self, n):
        for _ in range(n):
            assert self.s.step(), self.s.b.crashes

    def name_and_wavetable(self):
        for (r, c), text in NAMED.items():
            for pid, w in zip(NAMES, name_words(text)):
                self.s.setting(self.store(r, c), pid, w)
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x6E, 0, TAG_MSG, WT_PAD[0] << 4 | WT_PAD[1], 0,
                                                       0x8B, 8, 0))
        self.s.call(0x080A1718, APP, SCRATCH + 0x7C0)          # the Mode list's message: Wavetable
        self.steps(4)

    def wiring(self, image):
        """the eleven call sites as `image` has them, in emulated flash (the code already translated there dropped, so
        the next run takes the new bl: checked below by the texts)"""
        for a in SITES:
            self.uc.mem_write(a, image[a - BASE:a - BASE + 4])
            self.uc.ctl_remove_cache(a & ~0xFFF, (a & ~0xFFF) + 0x1000)

    def swap(self, r, c, image):
        """pad (r, c)'s Waveform screen up; then a different sample loaded into the pad as the browser loads one
        (FUN_080a0cfc: the file, the pad's 0x66, the Waveform screen again) -> (the view's refreshes after it, its record
        of the sample's text, its header label)"""
        self.wiring(image)
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, r << 4 | c))
        self.uc.mem_write(APP + 0x28, struct.pack("<H", r << 4 | c))
        for n in (2, 6):
            self.s.call(0x0809EAEC, APP, n, 0, 0)
            self.steps(4)
        self.waves.clear()
        self.uc.mem_write(SCRATCH + 0xA00, b"0:/Kit/Long.wav\0")
        self.uc.mem_write(SCRATCH + 0xA40, struct.pack("<IHH", TAG_REF, r << 4 | c, 0))
        assert self.s.call(0x080A0CFC, APP, SCRATCH + 0xA00, SCRATCH + 0xA40)[0], self.s.b.crashes
        self.steps(12)
        return ([h for v, h in self.waves if v == WAVE_V + 0x38], self.e.cstr(self.gui + WAVE_V + 0x46C4),
                self.labels.get(WAVE_V + 0x1BA8))

    def _dma2d_cr(self, uc, access, addr, size, value, _):
        cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
        if cr & 1:
            uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    def _dma2d(self, uc, access, addr, size, value, _):
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]  # noqa: E731
        if (value >> 16) & 7 == 3:                                       # register to memory: a fill
            nlr, omar, oor, opf, col = r(0x44), r(0x3C), r(0x40) & 0xFFFF, r(0x34) & 7, r(0x38)
            pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
            bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(opf, 1)
            for y in range(nl):
                uc.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def draw(self, full, partial):
        uc = self.uc
        uc.mem_write(SURF, struct.pack("<IHHBBH", BUF, W, H, 5, 1, 1))
        uc.mem_write(BUF, bytes(W * H))
        uc.mem_write(DC, struct.pack("<BBHII", full, partial, 0, SURF, 0))
        assert self.s.call(0x080AB5B8, self.gui + 0x280, DC)[0], self.s.b.crashes   # the GUI holder's draw
        return bytes(uc.mem_read(BUF, W * H))

    def shots(self):
        """-> {key: (pixels of both passes, header texts)}; also self.cells: Pads / FX grid / Mixer cell texts"""
        out = {}
        self.cells.clear()
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, 0))
        self.s.call(0x0809EAEC, APP, 2, 0, 0)
        self.steps(4)
        out["Pads"] = (self.draw(1, 0) + self.draw(0, 1), ())
        for key, (how, n), (r, c), labels in SHOTS:
            self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, r << 4 | c))
            self.uc.mem_write(APP + 0x28, struct.pack("<H", r << 4 | c))
            self.s.call(0x0809EAEC, APP, 2, 0, 0)
            self.steps(2)
            for a in labels:
                self.labels.pop(a, None)
            if how == "scr":
                self.s.call(0x0809EAEC, APP, n, 0, 0)
            else:
                self.uc.mem_write(SCRATCH + 0x7E0, struct.pack("<HHIHHiii", n, 0, TAG_MSG, r << 4 | c, 0, 0, 0, 0))
                self.s.call(0x080B5758, APP + 0x30, SCRATCH + 0x7E0)   # posted to the GUI as the app posts
            self.steps(4)
            out[key] = (self.draw(1, 0) + self.draw(0, 1), tuple(self.labels.get(a) for a in labels))
        return out


check("each of the eleven sites: stock's 4-byte bl in the stock image, another in this one (the stubs': test_rename.py); "
      "the Waveform screen's cell info call stock's", all(STOCK[a - BASE:a - BASE + 4] != IMG[a - BASE:a - BASE + 4]
                                                          for a in SITES) and STOCK[0x080A5526 - BASE:0x080A552A - BASE]
      == IMG[0x080A5526 - BASE:0x080A552A - BASE])

# ---------------- bank 2 live ----------------
u = Unit(True)
check("bank 2 live: b2_live() says yes", u.s.call(u.e.sym["b2_live"] & ~1)[1] == 1)
plain = u.shots()
u.wiring(STOCK)
plain_stock = u.shots()
same = [k for k in plain if plain[k][0] == plain_stock[k][0]]
check("bank 2 live, no pad named, no Wavetable pad: every screen (Pads, FX grid, Mixer, Waveform, the five pad headers) "
      "pixel for pixel stock's, both passes", len(same) == len(plain) == 10, sorted(set(plain) - set(same)))
u.wiring(IMG)
u.name_and_wavetable()
after = u.shots()
cells = dict(u.cells)
u.wiring(STOCK)
before = u.shots()
cells_stock = dict(u.cells)
u.wiring(IMG)
pads = {k[1]: t for k, t in cells.items() if k[0] == PADS_V and k[1] & 0xF < 4}          # the 16 pads (not EXT)
fx = {k[1]: t for k, t in cells.items() if k[0] == FX_V}
mix = {k[1]: t for k, t in cells.items() if k[0] == MIX_V}
wt_label = pads.get(0x02, "")
check("bank 2 live, the Pads screen (unchanged here): the names, the empty Wavetable pad's table, the files' names",
      pads.get(0x00) == "Bassline" and pads.get(0x01) == "Big Snare" and pads.get(0x03) == "HatOpen.wav"
      and wt_label.strip() != "" and len(pads) == 16, pads)
check("THE FX GRID: its 16 cells get exactly the Pads screen's text (split into its two lines by the same stock code)",
      fx == pads, (fx, pads))
check("THE MIXER: its 16 cells get exactly the Pads screen's text (stock's first 4 characters of it)", mix == pads, mix)
check("...where stock gave them the files' names (Kick 808.wav, Snare_Tight.wav) and the empty pad a blank",
      cells_stock.get((FX_V, 0x00)) == "Kick 808.wav" and cells_stock.get((FX_V, 0x01)) == "Snare_Tight.wav"
      and cells_stock.get((MIX_V, 0x00)) == "Kick 808.wav" and cells_stock.get((FX_V, 0x02), "").strip() == ""
      and cells_stock.get((FX_V, 0x03)) == "HatOpen.wav", cells_stock)
expect = {"Waveform": ("Bassline",), "Waveform, empty Wavetable pad": (wt_label,), "pad params (screen 0x23)": ("Bassline",),
          "GUI + 0x2a040 (GUI 0xbc)": ("Bassl",), "GUI + 0x1b640 (GUI 0xbb)": ("Bassl",),
          "GUI + 0x164a0 (GUI 0xab)": ("Bassline",), "step editor GUI + 0x41150 (GUI 0xad)": ("Bassline",)}
expect_stock = {"Waveform": ("Kick 808.wav",), "Waveform, empty Wavetable pad": ("   ",),
                "pad params (screen 0x23)": ("Kick 808.wav",), "GUI + 0x2a040 (GUI 0xbc)": ("Kick ",),
                "GUI + 0x1b640 (GUI 0xbb)": ("Kick ",), "GUI + 0x164a0 (GUI 0xab)": ("Kick 808.wav",),
                "step editor GUI + 0x41150 (GUI 0xad)": ("Kick 808.wav",)}
got = {k: tuple(x for x in after[k][1] if x is not None)[:1] for k in expect}
got_stock = {k: tuple(x for x in before[k][1] if x is not None)[:1] for k in expect}
check("THE HEADERS (Waveform screen, pad params, GUI + 0x2a040 / 0x1b640 / 0x164a0, the step editor): the pad's name, cut "
      "where stock cuts the file's name (5 characters on two of them); the empty Wavetable pad's Waveform header its table",
      got == expect, got)
check("...where stock showed the file's name (and a blank for the empty pad)", got_stock == expect_stock, got_stock)
diff = [k for k, _, _, _ in SHOTS if after[k][0] != before[k][0]]


def no_readout(px):
    """both passes without the title bar's loop box (x 256..318, PNG rows 4..15): monitor.c's live CPU / RAM figures,
    which move between the two runs (a Wavetable pad's tables come and go from the heap)"""
    px = bytearray(px)
    for p in range(2):
        for y in range(4, 16):
            o = p * W * H + y * W
            px[o + 256:o + 319] = bytes(63)
    return bytes(px)


pads_diff = [i for i, (a, b) in enumerate(zip(after["Pads"][0], before["Pads"][0])) if a != b]
check("...and every one of the nine screens drawn differs from stock's; the Pads screen is the same as before (its own "
      "hook) but for the title bar's CPU / RAM readout", len(diff) == 9 and no_readout(after["Pads"][0]) ==
      no_readout(before["Pads"][0]), ([k for k, *_ in SHOTS if k not in diff], len(pads_diff),
                                      sorted({(i % (W * H)) % W for i in pads_diff})[:3], sorted({(i % (W * H)) // W for i in pads_diff})))
u.s.card.files["long.wav"] = fwrig.wav16(9600, seed=5)
theirs = u.swap(0, 1, STOCK)                  # a named pad ("Big Snare"), stock's wiring
ours = u.swap(0, 0, IMG)                      # a named pad ("Bassline"), this build's
u.wiring(IMG)
check("A NEW SAMPLE INTO A NAMED PAD, its Waveform screen up (as the browser loads one): the screen sees it as stock does "
      "(its record of the sample's text the file's, not the name; the same refreshes as stock's), the header the name",
      len(ours[0]) == len(theirs[0]) >= 1 and ours[1] == theirs[1] == "0:/Kit/Long.wav" and ours[2] == "Bassline"
      and theirs[2] == "0:/Kit/Long.", (ours, theirs))
check("bank 2 live: no crash, no access outside memory", not u.s.b.crashes and not u.s.b.wild,
      (u.s.b.crashes[-2:], u.s.b.wild[:3]))

# ---------------- bank 2 erased (BBEXTRA.BIN never written) ----------------
u = Unit(False)
check("bank 2 erased: b2_live() says no", u.s.call(u.e.sym["b2_live"] & ~1)[1] == 0)
u.name_and_wavetable()
ours = u.shots()
cells = dict(u.cells)
u.wiring(STOCK)
theirs = u.shots()
same = [k for k in ours if ours[k][0] == theirs[k][0] and ours[k][1] == theirs[k][1]]
check("bank 2 erased, names stored, the Wavetable mode asked for: every screen pixel for pixel stock's, both passes, and "
      "every header the text stock gives it", len(same) == len(ours) == 10, sorted(set(ours) - set(same)))
check("...the cells' text the files' names, as stock's", cells.get((FX_V, 0)) == cells.get((MIX_V, 0)) == "Kick 808.wav"
      and cells == u.cells, cells.get((FX_V, 0)))
check("bank 2 erased: no crash, no access outside memory", not u.s.b.crashes and not u.s.b.wild,
      (u.s.b.crashes[-2:], u.s.b.wild[:3]))
print(f"\n{fails} failure(s)  [{time.time() - t0:.0f} s]")
sys.exit(1 if fails else 0)
