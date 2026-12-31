"""The Wavetable and Oscillator pad modes' interface (chopmode.c, chopmode_b2.c: the Mode list, the rows, the
invariants) under Unicorn.

Real firmware runs for: chop_set (the app's set handler for message 0x6e), chop_pages (-> chop_rows_page, bank 2),
chop_show_pad / chop_show_wave, chop_invariant, chop_header_mode, chop_register (-> chop_rows_register, bank 2) /
chop_defaults, chop_rows_label (bank 2: rename.c's pad_info_b2 asks it for an empty pad's label), from the patched image.
Stubbed: the settings store (FUN_08098d0c / FUN_08093e9c / FUN_08093ecc over a real store layout), stock's set-param
FUN_0809fa50 (recorded), the page builder FUN_08098d40, the row add FUN_080a5038 (recorded), the popup highlight.
Checked: the Mode list holds Oscillator then Wavetable last (9 entries, count 9); choosing Wavetable stores a Sample pad
+ P_WT (table 1 the first time, the last one again after), clears what a sample's playback would fight (loop, reverse,
loop fade, start, length, multisample) and leaves ChopShop; leaving it puts P_WT away (-table: not Wavetable, the table
kept for the way back); Oscillator the same with P_OSC (Saw the first time; put away into Width's bits 7..9), and
switching between the two keeps a Sample pad's settings; the popups highlight position 7 / 8; one rule for both
selectors (P_OSC wins: a store with both is an Oscillator pad everywhere; a table of 0 or below is kept, not in use;
any Shape but 0 is an Oscillator, as the engine has it); the POS
pages (Wave / Position / Sweep / Decay / Detune; Shape / Width / Sub / Detune / Sync / FM / FM Ratio / Decay) and
nothing of a sample's, stock's page for a kept table; the Wave and Shape rows cannot store "--"; a mode reset elsewhere
puts both away; a WAV loaded onto either keeps it; the rows
registered from bank 2 with their names, types and ranges (Wave "--" + 20, Decay 24 steps + Hold, Width 5..95 type 1,
Sync Off + 71 ratios, FM Ratio 11); the first values (Sweep +100 %, Decay 4 s, Width 50, FM Ratio 1); an empty pad's
label is its shape's / table's name; an empty pad's defaults hold no LFO 1 (JOEBOX 2's lfo_defaults at 0x080943b4) and
the loader's walk is hooked (lfo1_entry); with bank 2 erased the same 11 rows are registered by bank 1 under the same
xml names (numbers labelled '---' over the same ranges) and the Mode list reads '---' for Oscillator and Wavetable.
NOT run: the engine (test_wt.py, test_osc.py; the voice hookup: test_wtvoice.py, test_oscvoice.py), the glass.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP

from emu import Emu

BASE = 0x08040000
IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
img = open(IMG, "rb").read()
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


P_MODE, P_CHOP, P_WT, P_POS, P_SWEEP, P_DECAY, P_DETUNE = 0x8B, 0x14D, 0x18B, 0x192, 0x193, 0x163, 0x165
P_OSC, P_WIDTH, P_SUB, P_SYNC, P_FM, P_RATIO = 0x13D, 0x13E, 0x13F, 0x140, 0x141, 0x142
P_UNI = 0x164                                        # the Wavetable's Unison: 0 / 1 / 2 = 3 / 5 / 7 oscillators
POS_OSC, POS_WT = 7, 8
P_LOOPMODE, P_REVERSE, P_LOOPFADE, P_START, P_LENGTH, P_MULTISAM = 0x8E, 0x6C, 0xFA, 0x8F, 0x90, 0xEA
APP, REF = 0x24020088, 0x24062000
class Store(dict):
    """the cell's settings: stock's search / set are stubbed over this dict, and the same settings are kept in memory
    as a real store at the cell (0x24060000: {vt, entries, type 3, count, cap}) for code that reads the store itself
    (bank 2's wt_pad_sel, chopmode_b2.c sel())"""

    def _mirror(self):
        e.uc.mem_write(0x24061000, b"".join(struct.pack("<HHi", k, 0, v - (1 << 32) if v >> 31 else v)
                                            for k, v in ((k, v & 0xFFFFFFFF) for k, v in self.items())))
        e.uc.mem_write(0x24060000, struct.pack("<IIBBHH", 0, 0x24061000, 3, 0, len(self), 110))

    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        self._mirror()

    def update(self, *a, **kw):
        super().update(*a, **kw)
        self._mirror()


store = Store()
e.stub(0x08098D0C, value=0x24060000)
e.stub(0x08093E9C, lambda: e.uc.reg_write(UC_ARM_REG_R0, store.get(e.arg(1), 0) & 0xFFFFFFFF), value=None)
e.stub(0x08093ECC, lambda: store.__setitem__(e.arg(1), e.arg(2)))
sets = []


def set_param():
    sets.append((e.arg(2), e.arg(3)))
    store[e.arg(2)] = e.arg(3)


e.stub(0x0809FA50, set_param, value=7)
e.uc.mem_write(REF, struct.pack("<IHH", 0x080EAF38, 0x21, 0))


def choose(pos):
    sets.clear()
    e.call("chop_set", APP, REF, P_MODE, pos, 0)
    return list(sets)


# ---- the list ----
tbl = struct.unpack_from("<I", img, 0x0808D0E4 - BASE)[0]
names = []
for k in range(9):
    p = struct.unpack_from("<I", img, tbl - BASE + 4 * k)[0]
    names.append(img[p - BASE:img.index(b"\0", p - BASE)].decode())
check("the Mode list ends with Oscillator, Wavetable, the others where they were",
      names[-2:] == ["Oscillator", "Wavetable"] and names[:3] == ["Sample", "Clip", "Slicer"], names)
check("...count 9", img[0x0808CF0E - BASE:0x0808CF10 - BASE] == bytes.fromhex("0921"))

# ---- choosing it ----
store.update({P_MODE: 2, P_CHOP: 5, P_LOOPMODE: 2, P_REVERSE: 1, P_LOOPFADE: 300, P_START: 1000, P_LENGTH: 5000, P_MULTISAM: 0})
s = choose(POS_WT)
check("Wavetable chosen (from ChopShop): stock sets a Sample pad, ChopShop off, Wave = table 1",
      s[0] == (P_MODE, 0) and store[P_CHOP] == 0 and store[P_WT] == 1, (s, store))
check("...and what a sample's playback would fight is cleared: loop, reverse, loop fade, start, length, multisample",
      s[1:7] == [(P_LOOPMODE, 0), (P_REVERSE, 0), (P_LOOPFADE, 0), (P_START, 0), (P_LENGTH, 0), (P_MULTISAM, 0)], s)
check("...then, its first time as either mode, the starting values through stock's set: Poly Mode Poly 4, Detune 12, "
      "Attack 800 ms", s[7:] == [(0xA0, 2), (P_DETUNE, 12), (0x3C, 800)], s)
store[P_WT] = 14
store[P_LOOPMODE] = 1
s = choose(POS_WT)
check("chosen again while Wavetable: the table it had stays, nothing else is touched", store[P_WT] == 14 and s == [(P_MODE, 0)], s)
pops = []
e.stub(0x080BD74E, lambda: pops.append(e.arg(1)), value=0)
e.call("chop_show_pad", 0x24070000, 0, 0, 0)
check("the pad view's Mode popup highlights Wavetable (position 8)", pops == [POS_WT], pops)
s = choose(4)
check("Granular chosen: Wave put away (-14: not Wavetable, the table kept), stock gets mode 3",
      store[P_WT] == -14 & 0xFFFFFFFF and s == [(P_MODE, 3)], (s, store[P_WT]))
pops.clear()
e.call("chop_show_pad", 0x24070000, 0, 0, 0)
check("...and a plain Sample pad highlights Sample (0)", pops == [0], pops)
choose(POS_WT)
check("...Wavetable chosen again: its table (14) back", store[P_WT] == 14, store[P_WT])
s = choose(0)
check("Sample chosen from Wavetable: back to a plain Sample pad (stock's set gets mode 0; the table kept as -14)",
      store[P_WT] == -14 & 0xFFFFFFFF and s == [(P_MODE, 0)] and store[P_MODE] == 0, (s, store[P_WT]))

store.update({P_MODE: 0, 0xDF: 1, P_WT: 0})
choose(POS_WT)
check("chosen on an empty pad still on stock's template: 'Default Template' (0xdf) cleared, so a project load does not "
      "re-apply the template", store.get(0xDF) == 0, store.get(0xDF))

# ---- the Oscillator: chosen, kept, switched with Wavetable ----
store.update({P_MODE: 2, P_CHOP: 5, P_LOOPMODE: 2, P_REVERSE: 1, P_LOOPFADE: 300, P_START: 1000, P_LENGTH: 5000, P_MULTISAM: 0,
              P_WT: 0, P_OSC: 0, 0xDF: 1})
s = choose(POS_OSC)
check("Oscillator chosen (from ChopShop): stock sets a Sample pad, ChopShop off, Shape = Saw (1), Wave off, the sample's "
      "playback settings cleared, stock's template flag (0xdf) cleared",
      s == [(P_MODE, 0), (P_LOOPMODE, 0), (P_REVERSE, 0), (P_LOOPFADE, 0), (P_START, 0), (P_LENGTH, 0), (P_MULTISAM, 0)]
      and store[P_CHOP] == 0 and store[P_OSC] == 1 and store[P_WT] == 0 and store[0xDF] == 0, (s, store))
store[P_OSC] = 4
store[P_LOOPMODE] = 1
s = choose(POS_OSC)
check("chosen again while Oscillator: the shape it had stays (Sine), nothing else is touched", store[P_OSC] == 4 and s == [(P_MODE, 0)], s)
pops.clear()
e.call("chop_show_pad", 0x24070000, 0, 0, 0)
check("the pad view's Mode popup highlights Oscillator (position 7)", pops == [POS_OSC], pops)
s = choose(POS_WT)
check("Wavetable chosen from Oscillator: Shape cleared, Wave = table 1, still a Sample pad and nothing of it cleared",
      store[P_OSC] == 0 and store[P_WT] == 1 and s == [(P_MODE, 0)], (s, store[P_OSC], store[P_WT]))
s = choose(POS_OSC)
check("...and back: its Shape (Sine) back from Width's bits 7..9, Wave put away (-1)", store[P_OSC] == 4
      and store[P_WT] == -1 & 0xFFFFFFFF and store.get(P_WIDTH, 0) < 128 and s == [(P_MODE, 0)], (s, store[P_OSC], store[P_WT]))
s = choose(4)
check("Granular chosen from Oscillator: Shape cleared, stock gets mode 3", store[P_OSC] == 0 and s == [(P_MODE, 3)], s)
store.update({P_MODE: 0, P_OSC: 2, P_WT: 6})
pops.clear()
e.call("chop_show_pad", 0x24070000, 0, 0, 0)
check("a store with both selectors (P_OSC 2, P_WT 6: a corrupt or hand-edited project) is an Oscillator pad: the popup "
      "says Oscillator", pops == [POS_OSC], pops)
s = choose(POS_OSC)
check("...and choosing Oscillator on it keeps its shape and puts the stray Wave out of use (-6)",
      store[P_OSC] == 2 and store[P_WT] == -6 & 0xFFFFFFFF, store)
store.update({P_MODE: 0, P_OSC: 2, P_WT: 6, P_WIDTH: 40})
s = choose(POS_WT)
check("...choosing Wavetable on one: the Wave it held is its table (6), the Shape put away into Width's bits 7..9",
      store[P_OSC] == 0 and store[P_WT] == 6 and store[P_WIDTH] == 40 | 2 << 7, (store[P_OSC], store[P_WT], store[P_WIDTH]))
store.update({P_WIDTH: 0})
store.update({P_MODE: 0, P_OSC: 2, P_WT: 0})
sets.clear()
e.call("chop_set", APP, REF, P_OSC, 0, 0)
check("the Shape row cannot store '--' (it would leave the mode by the back door)", sets == [(P_OSC, 1)], sets)
e.call("chop_set", APP, REF, P_OSC, 5, 0)
check("...a shape is stored as chosen (Noise)", store[P_OSC] == 5)
store.update({P_OSC: 0, P_WT: 0})

# ---- the Wave row ----
choose(POS_WT)
sets.clear()
e.call("chop_set", APP, REF, P_WT, 0, 0)
check("the Wave row cannot store '--' (it would leave the mode by the back door)", sets == [(P_WT, 1)], sets)
e.call("chop_set", APP, REF, P_WT, 9, 0)
check("...a table is stored as chosen", store[P_WT] == 9)

# ---- the POS page ----
rows = []
e.stub(0x08098D40, value=1)
e.stub(0x080A5038, lambda: (rows.append((e.arg(1), e.arg(2))), e.w32(e.arg(0), e.r32(e.arg(0)) + 1)))
LIST = 0x24064000
store.update({P_POS: 250, P_SWEEP: -500, P_DECAY: 12, P_DETUNE: 7, P_UNI: 2})
e.w32(LIST, 9)
e.call("chop_pages", APP, REF, LIST, 1)
check("the POS page of a Wavetable pad: Wave, Position, Sweep, Decay, Detune, Unison, and nothing of a sample's",
      rows == [(P_WT, 9), (P_POS, 250), (P_SWEEP, -500 & 0xFFFFFFFF), (P_DECAY, 12), (P_DETUNE, 7), (P_UNI, 2)]
      and e.r32(LIST) == 6, (rows, e.r32(LIST)))
rows.clear()
store.update({P_OSC: 2, P_WIDTH: 30, P_SUB: 600, P_SYNC: 25, P_FM: 750, P_RATIO: 5, P_DECAY: 24})
e.w32(LIST, 9)
e.call("chop_pages", APP, REF, LIST, 1)
check("the POS page of an Oscillator pad (P_WT set too: the Oscillator wins): Shape, Width, Sub, Detune, Sync, FM, FM "
      "Ratio, Decay, and nothing of a sample's or a Wavetable's",
      rows == [(P_OSC, 2), (P_WIDTH, 30), (P_SUB, 600), (P_DETUNE, 7), (P_SYNC, 25), (P_FM, 750), (P_RATIO, 5), (P_DECAY, 24)]
      and e.r32(LIST) == 8, (rows, e.r32(LIST)))
labels = []
for osc, wt in ((2, 9), (5, 0), (9, 0), (0, 9), (0, 0)):
    store.update({P_OSC: osc, P_WT: wt})
    e.call("chop_rows_label", 0x24060000)
    a = e.uc.reg_read(UC_ARM_REG_R0)
    labels.append(e.cstr(a) if a else None)
check(f"an empty pad's label on the Pads screen (chop_rows_label): its shape's name (Square, Noise; an out-of-range shape plays "
      f"and reads Saw), else its table's (FM), else none: {labels}", labels == ["Square", "Noise", "Saw", "FM", None], labels)
store.update({P_OSC: 0, P_WT: 9, P_DECAY: 12})
rows.clear()
e.w32(LIST, 9)
e.call("chop_pages", APP, REF, LIST, 2)
check("...other pages are stock's (the envelope, the filter, the LFOs all work on it)", rows == [] and e.r32(LIST) == 9)
store.update({P_OSC: 0, P_WT: -9 & 0xFFFFFFFF, P_WIDTH: 30 | 2 << 7})
rows.clear()
e.w32(LIST, 9)
e.call("chop_pages", APP, REF, LIST, 1)
e.call("chop_rows_label", 0x24060000)
lab = e.uc.reg_read(UC_ARM_REG_R0)
check("a Sample pad with a kept table and Shape (P_WT -9, Width + 2 << 7) is neither: stock's POS page, no label",
      rows == [] and e.r32(LIST) == 9 and lab == 0, (rows, lab))
store.update({P_WT: 9, P_WIDTH: 30})

# ---- invariants ----
store.update({P_MODE: 1, P_WT: 9, P_OSC: 3, P_WIDTH: 30})
e.call("chop_invariant", 0x24060000)
check("a mode reset elsewhere (Clip) puts both selectors away (neither mode; table -9, Shape 3 in Width's bits 7..9)",
      store[P_WT] == -9 & 0xFFFFFFFF and store[P_OSC] == 0 and store[P_WIDTH] == 30 | 3 << 7, store)
store.update({P_MODE: 0, P_WT: 9, P_OSC: 3, P_MULTISAM: 1, P_WIDTH: 30})
e.call("chop_invariant", 0x24060000)
check("...and a Multisample pad cannot be either", store[P_WT] == -9 & 0xFFFFFFFF and store[P_OSC] == 0, store)
store.update({P_WIDTH: 30})
store.update({P_MODE: 0, P_WT: 9, P_OSC: 0, P_MULTISAM: 0})
e.call("chop_invariant", 0x24060000)
check("...a plain Sample pad keeps its", store[P_WT] == 9)
e.call("chop_header_mode", 0x24060000, P_MODE, 1)
check("a WAV loaded onto a Wavetable pad (its header says Clip): it stays Wavetable", store[P_MODE] == 0 and store[P_WT] == 9, store)
store.update({P_MODE: 0, P_WT: 0, P_OSC: 3})
e.call("chop_header_mode", 0x24060000, P_MODE, 2)
check("...and onto an Oscillator pad (Slicer): it stays Oscillator", store[P_MODE] == 0 and store[P_OSC] == 3, store)
store.update({P_OSC: 0})

# ---- registration and first values ----
lists, nums = [], []
SP = UC_ARM_REG_SP
xmls = {}
e.stub(0x0808C0D8, lambda: (lists.append((e.arg(1), e.cstr(e.arg(2)), e.r32(e.uc.reg_read(SP)),
                                          [e.cstr(e.r32(e.arg(3) + 4 * i)) for i in range(e.r32(e.uc.reg_read(SP)))])),
                            xmls.__setitem__(e.arg(1), e.cstr(e.r32(e.uc.reg_read(SP) + 4)))))
e.stub(0x0808C12C, lambda: (nums.append((e.arg(1), e.arg(2), e.cstr(e.arg(3)), e.r32(e.uc.reg_read(SP)), e.r32(e.uc.reg_read(SP) + 4))),
                            xmls.__setitem__(e.arg(1), e.cstr(e.r32(e.uc.reg_read(SP) + 8)))))
e.call("chop_register", 0x24001000)
wave = [l for l in lists if l[0] == P_WT]
decay = [l for l in lists if l[0] == P_DECAY]
check("Wave: '--' + the 20 tables, from bank 2", wave and wave[0][2] == 21 and wave[0][3][:3] == ["--", "Analog", "Warm"]
      and wave[0][3][-1] == "Dream", wave)
check("Decay (both modes): 24 steps, 0.1s .. 60s, then Hold", decay and decay[0][2] == 25 and decay[0][3][0] == "0.1s" and
      decay[0][3][-2:] == ["60s", "Hold"], decay)
uni = [l for l in lists if l[0] == P_UNI]
check("Unison (Wavetable): 3, 5, 7 oscillators, from bank 2", uni and uni[0][1:] == ("Unison:", 3, ["3", "5", "7"]), uni)
check("Position 0..100 %, Sweep -100..100 %, Detune 0..50 cents",
      [(n[0], n[1], n[3], n[4]) for n in nums if n[0] in (P_POS, P_SWEEP, P_DETUNE)] ==
      [(P_POS, 8, 0, 1000), (P_SWEEP, 9, -1000, 1000), (P_DETUNE, 1, 0, 50)], nums)
shape = [l for l in lists if l[0] == P_OSC]
sync = [l for l in lists if l[0] == P_SYNC]
ratio = [l for l in lists if l[0] == P_RATIO]
check("Shape: '--' + Saw, Square, Triangle, Sine, Noise", shape and shape[0][1:3] == ("Shape:", 6) and
      shape[0][3] == ["--", "Saw", "Square", "Triangle", "Sine", "Noise"], shape)
check("Sync: Off, then 1.0x .. 8.0x in tenths (72)", sync and sync[0][1:3] == ("Sync:", 72) and
      sync[0][3][:3] == ["Off", "1.0x", "1.1x"] and sync[0][3][25] == "3.4x" and sync[0][3][-1] == "8.0x", sync)
check("FM Ratio: 0.5, 1, 1.41, 2, 3, 3.5, 4, 5, 6, 7, 8", ratio and ratio[0][1:3] == ("FM Ratio:", 11) and
      ratio[0][3] == ["0.5", "1", "1.41", "2", "3", "3.5", "4", "5", "6", "7", "8"], ratio)
check("Width a plain number 5..95 (type 1: a percent knob's range would reach 3 %), Sub and FM 0..100 % (per mille)",
      [(n[0], n[1], n[2], n[3], n[4]) for n in nums if n[0] in (P_WIDTH, P_SUB, P_FM)] ==
      [(P_WIDTH, 1, "Width:", 5, 95), (P_SUB, 8, "Sub:", 0, 1000), (P_FM, 8, "FM:", 0, 1000)], nums)
check("the xml names: wtwave .. wtdetune, wtunison, oscshape, oscwidth, oscsub, oscsync, oscfm, oscfmratio",
      [xmls.get(i) for i in (P_WT, P_POS, P_SWEEP, P_DECAY, P_DETUNE, P_UNI, P_OSC, P_WIDTH, P_SUB, P_SYNC, P_FM, P_RATIO)] ==
      ["wtwave", "wtpos", "wtsweep", "wtdecay", "wtdetune", "wtunison", "oscshape", "oscwidth", "oscsub", "oscsync", "oscfm",
       "oscfmratio"], xmls)
added = []
e.stub(0x08093EF6, lambda: added.append((e.arg(1), e.arg(2))))
e.call("chop_defaults", 0x24060000)
check("first values: off, Position 0, Sweep +100 %, Decay 4 s (step 9), Detune 0",
      added[1:6] == [(P_WT, 0), (P_POS, 0), (P_SWEEP, 1000), (P_DECAY, 9), (P_DETUNE, 0)], added)
check("...Oscillator off; a new Oscillator pad: Saw (the Mode list's), Width 50, Sub 0, Sync Off, FM 0, FM Ratio 1",
      added[6:12] == [(P_OSC, 0), (P_WIDTH, 50), (P_SUB, 0), (P_SYNC, 0), (P_FM, 0), (P_RATIO, 1)], added)
check("...then the Wavetable's Unison 3 (0: the sound before the row)", added[12] == (P_UNI, 0), added)

added.clear()
e.call("lfo_defaults", 0x24060000, 0xDC, 0)
check("an EMPTY pad's defaults (bl @0x080943b4) are JOEBOX 2's: no LFO 1 (ids 8..0xd), as stock gives an empty pad none "
      "(an empty Oscillator / Wavetable pad gets its own: test_chopmode.py, test_savexml.py)",
      added[0] == (0xDC, 0) and not [a for a in added if 8 <= a[0] <= 0xD], added[:4])
B_ = 0x08040000


def bl_target(at):
    h1, h2 = struct.unpack_from("<HH", img, at - B_)
    s_ = (h1 >> 10) & 1
    off = (s_ << 24) | ((1 - (((h2 >> 13) & 1) ^ s_)) << 23) | ((1 - (((h2 >> 11) & 1) ^ s_)) << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    off -= (1 << 25) if s_ else 0
    return at + 4 + off


check("...hooked there, to the Sample pad's own lfo_defaults (as JOEBOX 2), and the cell loader's walk of a store "
      "(bl FUN_080947ec @0x08095a40) to lfo1_entry",
      bl_target(0x080943B4) == e.sym["lfo_defaults"] & ~1 == bl_target(0x0809423C)
      and bl_target(0x08095A40) == e.sym["lfo1_entry"] & ~1 and "lfo_defaults_tmpl" not in e.sym)

# ---- registration WITHOUT bank 2 (erased: b2_present() 0 while the app is built, as on a unit given BLACKBOX.bin alone) ----
# JOEBOX 2's pattern for what lives in bank 2: the rows stay registered (a project's values load and save: the loader
# sets a registered id's value as it is, savexml writes it), "---" where anything would show. These rows are on no
# page without bank 2, so they are plain numbers over their range: no name list of theirs in bank 1.
live_rows = {l[0]: ("list", l[2], xmls[l[0]]) for l in lists} | {n[0]: ("num", n[1], n[3], n[4], xmls[n[0]]) for n in nums}
ROWS = (P_WT, P_POS, P_SWEEP, P_DECAY, P_DETUNE, P_UNI, P_OSC, P_WIDTH, P_SUB, P_SYNC, P_FM, P_RATIO)
REG = 0x24070000                                     # the registry FUN_0808c158 points 0x2401f4fc at: 500 x 0x1c
e.uc.mem_write(REG, bytes(500 * 0x1C))
e.w32(0x2401F4FC, REG)
e.uc.mem_write(REG + 0x8B * 0x1C + 8, bytes(e.uc.mem_read(0x0808D0E4, 4)))   # the Mode list as stock's registration gives it
kept = bytes(e.uc.mem_read(0x08100000, 0xE0000))
e.uc.mem_write(0x08100000, b"\xff" * 0xE0000)
e.uc.mem_write(0x38800000, bytes(0x1000))            # no mark left in backup SRAM
lists.clear(); nums.clear(); xmls.clear()
e.call("chop_register", 0x24001000)
e.call("b2_present")
present = e.uc.reg_read(UC_ARM_REG_R0)
none_rows = {n[0]: n for n in nums if n[0] in ROWS}
same = all(i in none_rows and xmls.get(i) == live_rows[i][-1] and none_rows[i][2] == "---"
           and ((none_rows[i][1], none_rows[i][3], none_rows[i][4]) == ((1, 0, live_rows[i][1] - 1) if live_rows[i][0] == "list"
                                                                        else live_rows[i][1:4]))
           for i in ROWS)
check(f"bank 2 erased (b2_present() = {present}): the 12 rows registered all the same, by bank 1, under the xml names bank "
      f"2 gives them ({', '.join(xmls.get(i, '?') for i in ROWS)}), labelled '---', a list's row a number over its range "
      f"(Wave 0..20, Decay 0..24, Unison 0..2, Shape 0..5, Sync 0..71, FM Ratio 0..10), a number's its own",
      present == 0 and same and not [l for l in lists if l[0] in ROWS],
      ({hex(i): none_rows.get(i) for i in ROWS}, [l[:3] for l in lists]))
names = e.r32(REG + 0x8B * 0x1C + 8)
mode = [e.cstr(e.r32(names + 4 * k)) for k in range(9)]
check(f"... and the Mode list (stock's registration) reads '---' for Oscillator and Wavetable: {mode}",
      mode == ["Sample", "Clip", "Slicer", "ChopShop", "Granular", "New Rec", "New Multi", "---", "---"], mode)
e.uc.mem_write(0x08100000, kept)

print(f"{fails} failed")
sys.exit(1 if fails else 0)
