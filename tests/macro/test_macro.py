"""MAC1 .. MAC4 (2.12, macro.c), what one moves and what it costs: the whole firmware, noise at power-on, real plays. Their knobs
and bars: test_macro_ui.py; a CC, a MOD SEQ: test_macro_cc.py; the sends: test_macro_send.py; the files: test_macro_file.py; no
BBEXTRA.BIN: test_macro_off.py.
- A setting with a slot on a macro sounds, to the bit, as with that slot on Mod Wheel at the same value: Pitch on the six kinds of pad,
  Level, Pan, Filter of stock's own, Reverse of a Sample, a Clip and a Slicer, each of Main+'s nine; at 0 as with no slot; and the note
  that already sounds follows.
- FX 3's and FX 4's eight knobs, the Delay's Feedback, the Reverb's Decay and Damping: at 100 % as with the knob itself where its slot
  goes. The Delay's Feedback is in the second repeat, 2 s after the note: nothing of it is to be heard before, with the knob either.
- Slots add up: two macros on one setting = one with the two Amounts.
- A move is eased: never more than a quarter of what is left a block, 90 % in 24 ms, there within 75 ms, then nothing of it runs any
  more (the gate shut); a project's values are there at once, no block in between.
- No macro used: not one instruction more in any audio block than CYBER2.11, its own sound to the bit, on pads with LFO 2 and MOD SEQ
  sends, Main+ and a Reverse slot in use too; a frame of the Pads, Mixer and Mute screens at most 24 more on average (of 18,000 to 154,000); with Main+ or
  Reverse in use at most 300 (0.2 %): what 2.12's other parts look at then (Clip Speed, Texture; the macros' own share is 1).
- At rest, four slots on each of 16 pads: the slots' own cost, nothing of macro.c, tick_mac; moving, its few instructions.
The numbers and the sums of CYBER2.11: this script on its tree (python test_macro.py pin)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from macrig import *
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE

PIN = sys.argv[1:] == ["pin"]
AT = {"loopmode": 1, "loopmodes": 1, "samtrigtype": 1, "midimode": 1}
CLIP = {"loopmode": 1, "beatcount": 0, "quantsize": 7, "synctype": 5, "stretch": 0, "interpqual": 0, "polymode": 0, "envattack": 0, "envrel": 0}
SLICER = {**CLIP, "synctype": 1, "slicersync": 0, "quantsize": 0, "playthru": 1}
KINDS = {"Sample": (0, {}, 1), "Clip": (1, CLIP, 1), "Slicer": (2, SLICER, 1), "Granular": (3, {}, 1), "Oscillator": (0, {"oscshape": 1}, None),
         "Wavetable": (0, {"wtwave": 1}, None)}

u = Mac()
if not u.here and not PIN:
    check("this build has MAC1 .. MAC4 (macro.c)", False)
    done()


# ---- no macro used: 2.11's cost and sound. {what: ([instructions of 64 blocks], sound, {screen: (32 frames, the dearest)})}
WAS = {
    "LFO 2 and MOD SEQ on sends": (
        [61408, 58072, 57793, 57463, 57793, 57793, 58470, 57812, 57863, 57863, 57863, 57533, 58130, 58142, 58273, 57603, 103973, 77923, 77986, 77733,
         76832, 79076, 79482, 78816, 78533, 80789, 80510, 80180, 79633, 81904, 82710, 81933, 81104, 81984, 81984, 81654, 81371, 82722, 81984, 81654,
         81104, 81984, 82251, 81933, 81104, 82320, 81984, 81661, 81369, 82261, 82056, 81654, 81104, 82325, 82247, 81934, 81108, 82000, 82000, 81744,
         81389, 82617, 82002, 81679],
        "b5e8337cc95a11c9", {"pads": (4932768, 154491), "mixer": (580882, 99987), "mute": (899498, 95937)}),
    "Main+ in use, LFO 2 on its Cutoff": (
        [66791, 62284, 62834, 63164, 63164, 62961, 63183, 63234, 63234, 62354, 62904, 63501, 63513, 62764, 62974, 63304, 121702, 98597, 99093, 99097,
         99105, 98589, 98792, 99409, 99412, 98311, 98805, 99148, 99122, 99081, 99184, 99232, 99235, 98339, 98889, 99515, 99957, 98355, 98847, 99206,
         99193, 98564, 99142, 99190, 99529, 98297, 98863, 99457, 99472, 98297, 98863, 99190, 99527, 98562, 99140, 99188, 99194, 98315, 98881, 99475,
         99826, 98315, 98881, 99208],
        "cc3bdc9a0dd19a86", {"pads": (4995400, 156461), "mixer": (820438, 101090), "mute": (1620943, 98158)}),
    "Mod Wheel on Reverse": (
        [60681, 57345, 57066, 56736, 57066, 57071, 57743, 57085, 57136, 57477, 57136, 56806, 57403, 58299, 57546, 56876, 134274, 104827, 105014,
         104667, 104685, 104690, 105468, 104730, 105334, 105678, 104755, 104430, 104758, 104775, 105958, 105109, 105167, 105158, 104860, 104525,
         105122, 105672, 105160, 104830, 105160, 105508, 105122, 104809, 104855, 105191, 105232, 104830, 105434, 105437, 104855, 104599, 104857,
         105196, 105425, 105114, 105159, 105517, 104947, 104545, 105149, 105488, 105176, 104920],
        "05fc4be8c1230345", {"pads": (4997480, 156932), "mixer": (644326, 101659), "mute": (961870, 97613)}),
    "nothing": (
        [59080, 56329, 56341, 56062, 55732, 56062, 56062, 56739, 56081, 56132, 56132, 56132, 55802, 56399, 56411, 56542, 99334, 72648, 72458, 72790,
         72400, 72451, 72451, 72867, 72201, 72798, 72810, 72531, 72204, 72551, 72551, 73347, 72570, 72621, 72621, 72621, 72291, 72888, 73359, 72621,
         72291, 72621, 72621, 72888, 72570, 72621, 72957, 72628, 72289, 72886, 72972, 72621, 72291, 72628, 72953, 72889, 72574, 72637, 72637, 72711,
         72309, 72906, 73254, 72646],
        "b5e8337cc95a11c9", {"pads": (4929392, 154387), "mixer": (567058, 99457), "mute": (885258, 95409)}),
}
ON = {"LFO 2 and MOD SEQ on sends": [("fx1send", "lfo2", 0, 700), ("fx2send", "seq1g1", 0, 500)],
      "Main+ in use, LFO 2 on its Cutoff": [("pfcutoff", "lfo2", 0, -400)],
      "Mod Wheel on Reverse": [("reverse", "modwheel", 0, 1000)], "nothing": []}
SCREENS = {"pads": (2, 0), "mixer": (0x2E, 0), "mute": (0x2E, 1)}


def unused(what):
    pads = {}
    for p in range(16):
        kind = (KINDS["Sample"], KINDS["Clip"], KINDS["Slicer"], KINDS["Oscillator"])[p & 3]      # (Granular is a part of its own in 2.12)
        at = {**AT, **kind[1], "polymode": 2, "fx1send": 300 * (p % 3), "fx2send": 200 * (p % 2)}
        if "Main+" in what:
            at |= {"pfilter": 1, "pfcutoff": 600}
        pads[p] = (kind[0], at, ON[what] if not (what.startswith("Mod Wheel") and p & 3 == 3) else [], p & 3 if kind[2] else None)
    x = u.project(pads)
    u.load(x + " " * (120000 - len(x)))
    n, size = [0], {}

    def blk(uc, a, sz, _):
        if u.s.b.stage != stage[0]:
            return
        k = size.get((a, sz))
        if k is None:
            k = size[(a, sz)] = sum(1 for _ in u.md.disasm_lite(bytes(uc.mem_read(a, sz)), a)) or 1
        if stage[0] == "gui" and 0x0807ABC2 <= a < 0x0807AC40:      # (the wait for a DMA2D fill)
            return
        n[0] += k
    stage = ["audio"]
    u.steps(40)
    u.cc(0, 1, 100, steps=0)
    u.uc.hook_add(UC_HOOK_BLOCK, blk)
    u.uc.ctl_flush_tb()
    cost, h = [], hashlib.sha256()
    for b in range(64):
        if b == 16:
            for p in range(0, 16, 2):
                u.note(p, 60 if p & 3 != 2 else 36)
        n[0] = 0
        h.update(bytes.fromhex(u.blocks(1)))
        cost.append(n[0])
        u.s.disk_step()
    frames = {}
    stage[0] = "gui"
    gui = u.r32(0x24002E6C)
    for name, (no, mute) in SCREENS.items():
        u.screen(no, 4)
        u.uc.mem_write(gui + 0x3E258 + 0x1E40, bytes([mute]))
        u.steps(12)
        f = []
        for _ in range(32):
            n[0] = 0
            u.steps(1)
            f.append(n[0])
        frames[name] = (sum(f), max(f))
    return cost, h.hexdigest()[:16], frames


if PIN:
    for w, g in zip(ON, par(unused, [(w,) for w in ON], 4)):
        print(f"WAS[{w!r}] = {g!r}")
    sys.exit()
for w, g in zip(ON, par(unused, [(w,) for w in ON])):
    a, b = g[0], WAS[w][0]
    more = max(x - y for x, y in zip(a, b))
    print(f"   no macro, {w}: audio, 64 blocks {sum(a)} (2.11: {sum(b)}), a block's most over it {more}; frames " +
          ", ".join(f"{k} {v[0] / 32:.0f} ({WAS[w][2][k][0] / 32:.0f})" for k, v in g[2].items()))
    check(f"no macro used, {w}: not one instruction more in any of 64 blocks, idle and with notes, than CYBER2.11", more <= 0, [x - y for x, y in zip(a, b)])
    check("...its sound to the bit", g[1] == WAS[w][1], (g[1], WAS[w][1]))
    top = 300 if w[:3] in ("Mai", "Mod") else 24
    check(f"...a frame of the Pads, Mixer and Mute screens at most {top} more on average, the dearest {top + 76} (of 100,000: it draws the whole view)",
          all(v[0] <= WAS[w][2][k][0] + top * 32 and v[1] <= WAS[w][2][k][1] + top + 76 for k, v in g[2].items()), (g[2], WAS[w][2]))


# ---- on the pads: as Mod Wheel
def held(mode, prm, dest, src, amt, wav):
    """a note held, the source at 0, then at 127 / 128 of its way, then 60, under it"""
    u.load(u.project({0: (mode, {**AT, **prm}, [(dest, src, 0, amt)] if src else [], wav)}))
    u.steps(6)
    if mode in (1, 2):
        u.play()
    r, late = [], dest[:2] in ("pf", "pd") or (dest, mode) == ("reverse", 0)
    for i, v in enumerate((0, 127, 60)):
        if src == "modwheel":
            u.cc(0, 1, v, steps=0)
        elif src and not late:
            u.poke(0, v * 128 / 16383)
        u.steps(1)                                          # (a controller's byte is read within a block: by then ours have read their slots)
        if src and src != "modwheel":
            u.poke(0, v * 128 / 16383)
        u.steps(3)
        if not i:
            u.note(0, 36 if mode == 2 else 60)
            u.steps(3)
        r.append(u.blocks(40))
    return r


CUTS, REPEATS = {"pfilter": 1, "pfcutoff": 800}, {"pdtype": 1, "pdsend": 500, "pdtime": 20}
CASES = [(k, "pitch", 200, {}) for k in KINDS] + [(k, "reverse", 1000, {}) for k in ("Sample", "Clip", "Slicer")] + \
        [("Sample", d, a, p) for d, a, p in (("gaindb", -300, {}), ("panpos", 500, {}), ("dualfilcutoff", -500, {}), ("pfcutoff", -700, CUTS), ("pfres", 400, CUTS),
                                             ("pfmode", 1000, CUTS), ("pfilter", 1000, {"pfcutoff": 300}), ("pdsend", 700, REPEATS), ("pdfeedback", 500, REPEATS),
                                             ("pdtime", 300, REPEATS), ("pddiv", -500, {**REPEATS, "pdtype": 2}), ("pdtype", 600, REPEATS))]
got = par(held, [(KINDS[k][0], {**KINDS[k][1], **p}, d, src, a, KINDS[k][2]) for k, d, a, p in CASES for src in ("modwheel", "mod5", None)])
for name, some in (("Pitch on the six kinds of pad", CASES[:6]), ("Reverse of a Sample, a Clip, a Slicer", CASES[6:9]),
                   ("Level, Pan, Filter and Main+'s nine on a Sample", CASES[9:])):
    at = [3 * CASES.index(c) for c in some]
    check(f"{name}: with a slot on a macro to the bit as on Mod Wheel, at 0, 99 %, 47 % under one note",
          all(got[i] == got[i + 1] for i in at), [(c[:2], got[i], got[i + 1]) for c, i in zip(some, at) if got[i] != got[i + 1]][:3])
    check("...at 0 as with no slot; the note that sounds follows", all(got[i + 1][0] == got[i + 2][0] and got[i + 1][1:] != got[i + 2][1:] for i in at),
          [(c[:2], got[i + 1], got[i + 2]) for c, i in zip(some, at) if got[i + 1][0] != got[i + 2][0] or got[i + 1][1:] == got[i + 2][1:]][:3])


# ---- on the four effects: as the knob itself where the slot goes
def effect(r, prm, slots, blocks):
    x = u.project({0: (0, {**AT, "loopmode": 0, "fx1send": 1000, "fx2send": 1000}, [], 1)})
    if r >= FX3:
        x = fxcell(fxcell(x, FX3, {"fx34s1": 1000} if r == FX3 else {}), FX4, {"fx34s1": 1000} if r == FX4 else {})
    u.load(fxcell(x, r, prm, slots))
    u.steps(10)
    if slots:
        for k in range(4):
            u.mac(k, 1000)
    u.steps(40)
    u.note(0)
    u.steps(2)
    return [u.blocks(blocks // 8) for _ in range(8)]


FX = [(FX3, "fx3crush", 200, 700, 500, 240), (FX3, "fx3drive", 0, 600, 600, 240), (FX3, "fx3gain", 0, -18000, -500, 240), (FX3, "fx3bits", 16, 4, -800, 240),
      (FX4, "fx4depth", 0, 900, 900, 240), (FX4, "fx4feedback", 0, 570, 300, 240), (FX4, "fx4rate", 0, 69, 1000, 240), (FX4, "fx4delay", 0, 53, 1000, 240),
      (REVERB, "decay", 200, 800, 600, 240), (REVERB, "damping", 0, 500, 500, 240), (DELAY, "feedback", 0, 900, 900, 960)]
got = par(effect, [j for r, d, lo, hi, a, n in FX for j in ((r, {d: lo}, [(d, "mod%d" % (5 + n % 7 % 4), 0, a)], n), (r, {d: hi}, [], n), (r, {d: lo}, [], n))])
bad = [(d, got[3 * i:3 * i + 3]) for i, (_, d, *_) in enumerate(FX) if got[3 * i] != got[3 * i + 1] or got[3 * i] == got[3 * i + 2]]
check("the eight knobs of FX 3 and FX 4, the Reverb's Decay and Damping, the Delay's Feedback: a macro at 100 % sounds, to the bit, as the knob "
      "where its slot goes, and not as where it stands", not bad, bad[:2])
late = [a == b for a, b in zip(got[-3], got[-1])]
check("...the Delay's Feedback: nothing of it before its second repeat, with the knob either", late[:4] == [True] * 4 and not late[-1] and
      [a == b for a, b in zip(got[-2], got[-1])] == late, late)


# ---- slots add up
def two(slots, prm):
    u.load(u.project({0: (0, {**AT, **prm}, slots, 1)}))
    for k in range(4):
        u.mac(k, 1000)
    u.steps(40)
    u.note(0)
    u.steps(2)
    return u.blocks(60)


got = par(two, [j for d, p in (("pitch", {}), ("pfcutoff", {"pfilter": 1, "pfcutoff": 100})) for j in
                (([(d, "mod5", 0, 300), (d, "mod6", 1, 200)], p), ([(d, "mod7", 0, 500)], p), ([(d, "mod8", 0, 300)], p))])
check("two macros on one setting add up: 30 % + 20 % as one at 50 % (Pitch, Main+'s Cutoff)", got[0] == got[1] != got[2] and got[3] == got[4] != got[5], got)


# ---- how one moves
def glide():
    u.load(u.project({0: (0, AT, [("pitch", "mod5", 0, 500)], 1)}))
    ran = []
    at = u.sym["mac_tick"] & ~1
    u.uc.hook_add(UC_HOOK_CODE, lambda *a: ran.append(1), begin=at, end=at)
    u.uc.ctl_flush_tb()
    u.blocks(8)
    rest = (len(ran), u.gate())

    def move(v, n=40):
        u.mac(0, v)
        u.s.gui_frame()
        out = [u.heard(0)]
        for _ in range(n):
            u.blocks(1)
            out.append(u.heard(0))
        return out
    up, ran[:] = move(1000), []
    u.blocks(8)
    return rest, up, (len(ran), u.gate()), move(992), move(0)


rest, up, after, step, down = par(glide, [()])[0]
left = [1 - v for v in up]
check("before it is moved: not a block of mac_tick, its gate shut", rest == (0, 0), rest)
check("0 to 100 %: a quarter of what is left a block at most, 90 % within 9 blocks (24 ms), exactly there within 28 (75 ms)",
      all(a - b <= a * 0.25 + 1e-6 or a < 0.0005 for a, b in zip(left, left[1:])) and up[9] >= 0.9 and up[28] == 1.0 and up == sorted(up), [round(v, 4) for v in up])
check("...then nothing of it runs any more, the gate shut", after == (0, 0), after)
check("a CC's step (0.8 %): 0.2 % a block at most", max(a - b for a, b in zip(step, step[1:])) <= 0.0021 and abs(step[-1] - 0.992) < 1e-6, step[:6])
check("down to 0, exactly", down[-1] == 0.0 and down == sorted(down, reverse=True), down[-4:])


def loads():
    """a project's values: seen at every block while another comes in"""
    x = lambda *v: fxcell(u.project({0: (0, AT, [("pitch", "mod5", 0, 500)], 1)}), EQ, {f"macro{k + 1}": a for k, a in enumerate(v) if a})
    u.load(x(1000, 0, 300))
    seen, block = [], u.s.audio_block

    def audio(*a):
        ok = block(*a)
        v = tuple(round(u.heard(k), 4) for k in range(4))
        if not seen or seen[-1] != v:
            seen.append(v)
        return ok
    u.s.audio_block = audio
    u.load(x(200, 700, 0, 1000))
    u.load(u.boot)
    return seen, u.macs()


seen, macs = par(loads, [()])[0]
check("another project: its values at once, no block in between, and all 0 in one that has none", seen == [(1.0, 0.0, 0.3, 0.0), (0.2, 0.7, 0.0, 1.0), (0.0,) * 4] and
      macs == [0] * 4, (seen, macs))


# ---- the cost with slots on them
def slots(n, moved):
    """16 pads with n slots each on the macros, `moved` of these moved -> a block's instructions, tick_mac's own (mac_tick in it), over the same blocks"""
    D = ["gaindb", "dualfilcutoff", "pitch", "panpos"]
    u.load(u.project({p: (0, {**AT, "polymode": 0}, [(D[(p + q) & 3], f"mod{5 + q}", 0, 300) for q in range(n)], p & 3) for p in range(16)}) + " " * 40000)
    for p in range(16):
        u.note(p)
    u.steps(12, gui=False)
    u.count_on("tick_mac")
    for k in range(moved):
        u.mac(k, 800)
    u.s.gui_frame()
    t = []
    for _ in range(4):
        u.tot = 0
        u.blocks(1)
        t.append(u.tot)
    return sum(t[1:]) / 3, u.fn["tick_mac"][1:]


COST = [(0, 0), (0, 1), (0, 4), (1, 0), (4, 0), (4, 1), (4, 4)]
got = dict(zip(COST, par(slots, COST)))
at = {k: v[0] - got[0, 0][0] for k, v in got.items()}
print(f"   16 pads, a note each: {got[0, 0][0]:.0f} instructions a block; a slot each on a macro at 0 {at[1, 0]:+.0f}, four each {at[4, 0]:+.0f}; one macro moving "
      f"{at[0, 1]:+.0f}, four {at[0, 4]:+.0f}; with four slots a pad, the settings they move included (stock's, as an LFO moves them): {at[4, 1]:+.0f}, {at[4, 4]:+.0f}")
check("at 0 nothing of macro.c, tick_mac runs, whatever the slots", not any(got[k][1] for k in ((0, 0), (1, 0), (4, 0))) and all(len(got[k][1]) == 3 for k in ((0, 1), (4, 4))),
      {k: v[1] for k, v in got.items()})
check("16 pads with a slot each: 700 instructions a block more at most, with four each 2,500 (stock's own reading of a slot, 34 to 47)",
      at[1, 0] <= 700 and at[4, 0] <= 2500, at)
check("one macro moving: 113 instructions a block at most, four 212, whatever the pads (3 of them Texture's bit in tick_mac)", at[0, 1] <= 113 and at[0, 4] <= 212, (at, got[0, 1], got[0, 4]))
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
