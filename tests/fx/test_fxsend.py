"""The FX button's page order, the FX grid's "..." buttons and the FX sends' modulation (src/fx/fxsend.c, bank 2; the
stubs fx_order / fx_send in src/name/rename_thunk.S, the call sites in patches/fxsend.py).

Run real, the whole firmware under Unicorn (fwrig.Sim: boot, GUI / disk / audio tasks), once with bank 2 live and once
with it erased (BBEXTRA.BIN never written). A project with Sample pads loads through the real loader, with stock
<modsource> slots on the sends: pad (0,0) FX 1 from LFO 2 (Amount 50 %), pad (0,1) FX 2 from CC 74 on channel 1, a
Clip pad (1,0) FX 1 from LFO 3. The FX button is FUN_080a2e60's button 4, the "..." are pressed through stock's own
button touch handlers (FUN_080a3834 / FUN_080a3898, up the real widget chain to the view's notify), a CC arrives as
the engine's MIDI event (type 7, posted to the engine bus as the MIDI parser posts it), notes as pad messages.
Checked, bank 2 live:
  - FX from any screen -> the FX grid (0x30) -> XY (0x37) -> EQ (0x36) -> the grid;
  - the grid: its notify is ours, FX 1 / FX 2 one row up (y 56, 53 px), "..." (exactly three dots, font 5, ids
    0x7e6 / 0x7e7) under them in the bottom row, children of the view, always shown; a press with no pad picked
    does nothing;
  - "..." opens stock's MOD page (screen 0x13) for the PICKED pad and that send (not the selected pad, not the focused
    knob): its pad, target, title "MOD: FX2 Send", its rows from the pad's slots; BACK -> the grid; stock's Learn there
    puts the CC slot on the picked pad's send;
  - LFO 1 / 2 / 3 on a send: at every block the gain stock's mix gets is the fader's times 10^(Amount x LFO / 500)
    (the slots added up), at most 1, the send not mixed at or below 0 (x <= 0): LFO 2 on (0,0), LFO 1 (stock's,
    the newest note's) + LFO 3 on (1,0); the Clip / Slicer sites (0x08068bb0 / 0x08068c04, no Clip pad plays under
    the rig) through the stub with a pad's own LFO 1 (+ 0x388); a send with no slot reaches stock's mix with stock's
    gain, bit for bit;
  - CC on a send moves the fader through stock's set path: CC 127 -> 1000 (100 %), 0 -> 0, 64 -> 504 in the pad's
    settings store (what a fader move sets and stock saves) and the grid's send bar with it, a send at 0 opens; a CC on
    another channel / number does nothing; the CC Learn heard does not move the fader, the learned one (channel 5) does;
    a fader moved by hand stays until the CC moves again;
  - an LFO 2 / 3 a send no longer uses stops being worked out (lfo.c's flag), also when the summary, still behind,
    marked it again; one another recorded route uses stays;
  - the cost: instructions in the stubs and fxsend.c per audio block and per GUI frame (printed and bounded).
FX 3 / FX 4 (fx34.c's page 2 of the grid), bank 2 live: a preset's <modsource dest="fx3send"> loads onto the pad; the
same "..." open stock's MOD page on the picked pad's FX 3 / FX 4 send (target 0x14e / 0x14f, "MOD: FX3 Send" /
"MOD: FX4 Send"), BACK -> page 2; Learn puts the CC slot there; the CC moves row 4's send (stock's set path) and the bar;
LFO 2 on pad (0,1)'s FX 3 (fader 600, 80 %): fx34's send mix gets the fader's gain x 10^(Amount x LFO / 500), 0 at
x <= 0; a send at fader 0 with an LFO opens at the bar position Amount x LFO (2.7: 10^(2 (Amount x LFO / 1000 - 1)),
closed where that is <= 0); saved as <modsource dest="fx3send" / "fx4send">, back after a reload, the CC still moving it.
LFO 1 on a Clip / Slicer pad's FX 3 (the call site gives the pad's kind), an Amount edited in place (counts once the pad
is read again), an LFO 2 taken off a pad's FX 3 (no longer worked out).
Bank 2 erased: stock's page order, stock's grid (vtable, rects, no "..."), stock's gains, a CC moves nothing.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from unicorn.arm_const import UC_ARM_REG_R4, UC_ARM_REG_S0, UC_ARM_REG_SP

import fwrig
from emu import RET

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
GUI_PTR = 0x24002E6C
GRID, GRID_VT, MODV = 0x6BD40, 0x080F0808, 0x83F58
G_FX1, G_FX2, G_DOTS1, G_DOTS2, G_BAR1, G_BAR2 = 0x1A34, 0x1BD4, 0x26F0, 0x2790, 0x2254, 0x2300
TAG_REF, TAG_MSG = 0x080EAF38, 0x080CFBA4
MIX = 0x0804DB4C
LFO_STATE = 0x56800                                   # lfo.c / lfo.h: master_block + LFO_OFFSET
J3_PTR, J3_FXS = 0x56800 + 0x3E104, 0x40 + 0x8F0 + 0xC0 + 0x140   # j3.h: J3_PTR_OFFSET in master_block, J3_FXS in J3
WAVS = {"s0.wav": fwrig.wav16(96000, seed=1), "s1.wav": fwrig.wav16(96000, seed=2)}
PADS = {(0, 0): "s0.wav", (0, 1): "s1.wav", (0, 2): "s0.wav", (1, 0): "s1.wav"}
MODS = {(0, 0): '<modsource dest="fx1send" src="lfo2" slot="0" amount="800"/>',
        (0, 1): '<modsource dest="fx2send" src="midicc" mchan="0" ccnum="74" slot="0" amount="1000"/>\n'
                '<modsource dest="fx3send" src="lfo2" slot="0" amount="800"/>',
        (0, 2): '<modsource dest="fx3send" src="lfo3" slot="0" amount="1000"/>',
        (1, 0): '<modsource dest="fx1send" src="lfo1" slot="0" amount="400"/>\n'
                '<modsource dest="fx1send" src="lfo3" slot="1" amount="-300"/>\n'
                '<modsource dest="fx3send" src="lfo1" slot="0" amount="400"/>'}
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


def f32(u):
    return struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]


def with_project(booted):
    x = booted.decode("utf-8")
    for (r, c), f in PADS.items():
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        mod = "".join(f"{m.group(1)}{line}\n" for line in MODS[r, c].split("\n")) if (r, c) in MODS else ""
        x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\{f}" type="sample">\n'
                                  f'{m.group(1)}<params {m.group(2)}/>\n{mod}')
    return x.encode("utf-8")


class Unit:
    def __init__(self, b2live):
        self.s = s = fwrig.Sim(fwrig.IMAGE, b2live, dict(WAVS))
        assert s.ok, s.b.crashes
        self.e, self.uc = s.e, s.uc
        ran, one, booted = s.save_project()
        assert ran and one
        s.settle(5)
        assert s.request_load(with_project(booted))[0]
        for k in range(60):
            assert s.step(gui=k % 3 == 0), s.b.crashes
        self.gui = self.e.r32(GUI_PTR) & 0xFFFFFFFF
        self.V, self.M = self.gui + GRID, self.gui + MODV
        for (r, c), v in {(0, 0): (500, 0), (0, 1): (1000, 0), (1, 0): (700, 0)}.items():
            self.amsg(r, c, 0xD9, v[0])
            self.amsg(r, c, 0xDA, v[1])
        for k in (0, 1):                             # LFO 2 / 3 of pads (0,0) / (1,0): a sine at 1/32 (a cycle in ~12 blocks)
            self.amsg(0, 0, 0x1A9 + 4 * k, 4)
            self.amsg(0, 0, 0x1AA + 4 * k, 14)
            self.amsg(1, 0, 0x1A9 + 4 * k, 4)
            self.amsg(1, 0, 0x1AA + 4 * k, 14 - k)      # (1,0)'s LFO 3 at 1/6 beat: apart from its LFO 2
        self.amsg(1, 0, 0x9, 20000)                  # pad (1,0)'s LFO 1 (stock's, per note): Rate fast
        self.sel(0, 0)
        self.steps(20)

    def tcall(self, fn, *args, count=60_000_000):
        """fn(args) on the GUI task below its frame; a HAL_Delay yields to one audio block, then it goes on"""
        s, uc = self.s, self.uc
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        pc, skip = fn, False
        for _ in range(200):
            s.running, s.yielded, s.skip_yield = "gui", False, skip
            uc.emu_start(pc | 1, RET, count=count)
            s.running = None
            pc = uc.reg_read(UC_ARM_REG_PC)
            if not s.yielded:
                break
            ctx = uc.context_save()
            assert s.audio_block(), s.b.crashes
            uc.context_restore(ctx)
            skip = True
        assert pc == RET, (hex(fn), hex(pc))
        r = uc.reg_read(UC_ARM_REG_R0)
        uc.context_restore(saved)
        return r

    def steps(self, n=4):
        for _ in range(n):
            assert self.s.step(), self.s.b.crashes

    def screen(self):
        return self.e.r8(APP + 0x8CA4)

    def sel(self, row, col):
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, row << 4 | col))

    def screen_to(self, n):
        self.tcall(0x0809EAEC, APP, n, 0, 0)
        self.steps()

    def button(self, kind, btn=0):
        """a hardware button as FUN_080a2e60 gets it: 0xf9 + 4 FX, 7 BACK"""
        self.uc.mem_write(SCRATCH + 0x700, struct.pack("<HHIHHiii", kind, 0, 0, 0, 0, btn, 0, 0))
        self.tcall(0x080A2E60, APP, SCRATCH + 0x700)
        self.steps()
        return self.screen()

    def amsg(self, row, col, pid, value):
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x6E, 0, TAG_MSG, row << 4 | col, 0, pid, value, 0))
        self.tcall(0x080A1718, APP, SCRATCH + 0x7C0)
        self.steps(2)

    def store(self, row, col):
        self.uc.mem_write(SCRATCH + 0x780, struct.pack("<IH", TAG_REF, row << 4 | col))
        return self.s.call(0x08098D0C, APP, SCRATCH + 0x780)[1]

    def get(self, row, col, pid):
        return self.s.setting(self.store(row, col), pid)

    def mods(self, row, col):
        cl = APP + 0x1840 + col * 0x30 + row * 0xF0
        p, n = self.e.r32(cl + 0x10) & 0xFFFFFFFF, self.e.r16(cl + 0x14)
        return [struct.unpack("<iHHh", bytes(self.uc.mem_read(p + 12 * i, 10))) for i in range(n)]

    def pick(self, row, col):
        """a pad tapped on the FX grid (the cell's press, kind 3, through the view's notify as its vtable has it)"""
        vt = self.e.r32(self.V) & 0xFFFFFFFF
        self.uc.mem_write(SCRATCH + 0x7A0, struct.pack("<HHIHHiii", 3, 0, 0, row << 4 | col, 0, 0, 0, 0))
        self.tcall(self.e.r32(vt + 0x30) & 0xFFFFFFFE, self.V, SCRATCH + 0x7A0)
        self.steps(2)

    def press(self, btn):
        self.uc.mem_write(SCRATCH + 0x800, bytes(0x40))
        self.tcall(0x080A3834, btn, SCRATCH + 0x800, 0)
        self.steps(2)
        self.tcall(0x080A3898, btn, SCRATCH + 0x800, 0)
        self.steps(4)

    def rect(self, w):
        return struct.unpack("<iiii", self.uc.mem_read(w + 4, 16))

    def text(self, w, at=0x65):
        return bytes(self.uc.mem_read(w + at, 24)).split(b"\0")[0].decode("latin1")

    def children(self, panel):
        out, c = [], self.e.r32(panel + 0x18) & 0xFFFFFFFF
        while c and len(out) < 64:
            out.append(c)
            c = self.e.r32(c + 0x20) & 0xFFFFFFFF
        return out

    def cc(self, ch, num, val):
        """a MIDI CC as the parser FUN_0804cb1c posts it to the engine (event type 7: channel, number, value << 7)"""
        self.uc.mem_write(SCRATCH + 0x600, struct.pack("<B7xIIIHH", 7, ch, num, val << 7, 0, 0))   # FUN_08044cc4: data2 << 7
        self.s.call(fwrig.POST, self.s.bus(), SCRATCH + 0x600, on="gui")
        self.steps(3)

    def master(self):
        return self.e.r32(0x38800F70) & 0xFFFFFFFF


def class_b(u, gain=0.5):
    """the stub as the Clip / Slicer render calls it (@0x08068c04 FX 1, @0x08068bb0 FX 2): r4 = pad (1,0)'s engine object,
    r3 = its send gain (+0xb84 / +0xb88), s0 = the gain; stock's mix stubbed to catch what it gets -> {send: s0 | None}"""
    e, uc = u.e, u.uc
    p0 = e.r32(0x2400A9C0 + 0x9A74) + 0x12810                 # the pads (ccvis.c engine_pad0), not a pinned address
    for _ in range(4):
        p0 = (e.r32(p0) & 0xFFFFFFFF) + 0x10
    p0 -= 0x10
    pad = next(a for a in (p0 + i * 0x1390 for i in range(16)) if e.r32(a + 0x18) & 0xFFFF == 0x100)
    keep = bytes(uc.mem_read(pad + 0x388, 8))
    uc.mem_write(pad + 0x38C, struct.pack("<f", 0.25))     # a Clip / Slicer pad's LFO 1 (its source object + 0x388)
    got = {}
    for send, off_ in ((0, 0xB84), (1, 0xB88)):
        seen = []
        e.stubs[MIX] = lambda: (seen.append(f32(uc.reg_read(UC_ARM_REG_S0))), e.ret(0))
        uc.reg_write(UC_ARM_REG_R4, pad)
        uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", gain))[0])
        ok = u.s.b.run(e.sym["fx_send"] & ~1, RET, u.s.audio_sp - 0x40, 2_000_000, "audio", (SCRATCH + 0x900, SCRATCH + 0x940, 0, pad + off_))
        del e.stubs[MIX]
        got[send] = (ok, seen[0] if seen else None)
    uc.mem_write(pad + 0x388, keep)
    return got


def bl_target(img, at):
    h1, h2 = struct.unpack_from("<HH", img, at - 0x08040000)
    s_, imm10, j1, j2, imm11 = (h1 >> 10) & 1, h1 & 0x3FF, (h2 >> 13) & 1, (h2 >> 11) & 1, h2 & 0x7FF
    i1, i2 = 1 - (j1 ^ s_), 1 - (j2 ^ s_)
    off = (s_ << 24 | i1 << 23 | i2 << 22 | imm10 << 12 | imm11 << 1)
    return at + 4 + (off - (1 << 25) if s_ else off)


def sites_patched(u):
    """the FX button's three set_screen calls -> fx_order, the four send mixes -> fx_send (the stubs, bank 1)"""
    img = open(fwrig.IMAGE, "rb").read()
    return ([bl_target(img, a) for a in (0x080A32B2, 0x080A32BE, 0x080A32CA)] == [u.e.sym["fx_order"] & ~1] * 3
            and [bl_target(img, a) for a in (0x0805AA2A, 0x0805AA42, 0x08068BB0, 0x08068C04)] == [u.e.sym["fx_send"] & ~1] * 4
            and [bl_target(open(fwrig.STOCK, "rb").read(), a) for a in (0x080A32B2, 0x0805AA2A, 0x08068C04)]
            == [0x0809EAEC, MIX, MIX])


def fx_cycle(u):
    u.screen_to(2)
    return [u.button(0xF9, 4) for _ in range(4)]


# ======================================================================================================== bank 2 erased
off = Unit(False)
check("bank 2 erased: the FX button steps stock's pages, XY 0x37 -> grid 0x30 -> EQ 0x36 -> XY", fx_cycle(off) == [0x37, 0x30, 0x36, 0x37],
      fx_cycle(off))
check("the image: the FX button's three set_screen calls go to the stub fx_order, the four send mixes to fx_send",
      sites_patched(off))
cb = class_b(off)
check("...bank 2 erased, the Clip / Slicer send sites through the stub reach stock's mix with the gain as it was (s0 kept)",
      cb == {0: (True, 0.5), 1: (True, 0.5)}, cb)
off.screen_to(0x30)
off.pick(0, 1)
check("...the FX grid is stock's: its vtable, FX 1 / FX 2 at (1,1) / (288,1) 30 x 109, no \"...\" among its children",
      off.e.r32(off.V) & 0xFFFFFFFF == GRID_VT and off.rect(off.V + G_FX1) == (1, 1, 30, 109)
      and off.rect(off.V + G_FX2) == (288, 1, 30, 109)
      and not {off.V + G_DOTS1, off.V + G_DOTS2} & set(off.children(off.V)), off.children(off.V))
gains_off = {}


def mix_rec(u, out):
    def h(uc, a, sz, d):
        if a != MIX:
            return
        lr = uc.reg_read(UC_ARM_REG_LR) & 0xFFFFFFFE
        out.setdefault("calls", []).append((u.s.blocks, uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF, f32(uc.reg_read(UC_ARM_REG_S0)), lr))
    return u.uc.hook_add(UC_HOOK_CODE, h, begin=MIX, end=MIX)


h = mix_rec(off, gains_off)
for (r, c) in ((0, 0), (0, 1), (1, 0)):
    off.s.pad_msg(0x42, r, c, 60, 100)
off.steps(30)
off.uc.hook_del(h)
g_off = sorted({round(g, 6) for _, _, g, _ in gains_off.get("calls", [])})
check("...the sends reach stock's mix with stock's gains only (fader 500 -> 0.1, 700 -> 0.2512, 1000 -> 1.0)",
      g_off == [0.1, 0.251189, 1.0], g_off)
before = off.get(0, 1, 0xDA)
off.cc(0, 74, 127)
off.steps(6)
check("...a CC on a send's CC slot moves nothing", off.get(0, 1, 0xDA) == before == 0, (before, off.get(0, 1, 0xDA)))
check("...the fx3send slots (an unknown name to stock) put nothing on the pads' FX 1 / FX 2 sends",
      [m for m in off.mods(0, 1) if m[2] in (0xD9, 0xDA)] == [(1000, 0x8000 | 74, 0xDA, 0)]
      and not [m for m in off.mods(0, 2) if m[2] in (0xD9, 0xDA)], (off.mods(0, 1), off.mods(0, 2)))
del off

# ======================================================================================================== bank 2 live
u = Unit(True)
check("bank 2 live: the FX button steps the grid 0x30 -> its FX 3 / FX 4 page (0x30 again, fx34.c) -> XY 0x37 -> EQ 0x36, "
      "from any screen the grid first", fx_cycle(u) == [0x30, 0x30, 0x37, 0x36], fx_cycle(u))
check("...then EQ -> the grid (FX 1 / FX 2)", u.button(0xF9, 4) == 0x30)
u.screen_to(0x37)
check("...from XY (opened otherwise) the next is EQ", u.button(0xF9, 4) == 0x36)

V = u.V
u.screen_to(0x30)
vt = u.e.r32(V) & 0xFFFFFFFF
fx = u.e.sym.get("fxs_grid_notify", 0) & ~1
# fx34.c wraps it after fxs_frame (wavetable_b2.c): the grid's vtable is fx34's copy in the J3 block (its notify / message
# slots first), whose struct keeps the slots it replaced just before it (next[0] / next[1]): fxs_grid_notify and stock's
check("the FX grid's vtable: fx34.c's copy (J3 block), chaining its notify to fxs_grid_notify; every other word stock's",
      0xC0000000 <= vt < 0xC4000000 and u.e.r32(vt - 8) & 0xFFFFFFFE == fx
      and u.e.r32(vt - 4) & 0xFFFFFFFF == struct.unpack_from("<I", open(fwrig.STOCK, "rb").read(), GRID_VT - 0x08040000 + 4 * 13)[0]
      and [u.e.r32(vt + 4 * i) & 0xFFFFFFFF for i in range(14) if i not in (12, 13)]
      == [struct.unpack_from("<I", open(fwrig.STOCK, "rb").read(), GRID_VT - 0x08040000 + 4 * i)[0] for i in range(14) if i not in (12, 13)],
      hex(vt))
d1, d2 = V + G_DOTS1, V + G_DOTS2
kids = u.children(V)
check("FX 1 / FX 2 one row up: (1,56) / (288,56), 30 x 53", (u.rect(V + G_FX1), u.rect(V + G_FX2)) == ((1, 56, 30, 53), (288, 56, 30, 53)),
      (u.rect(V + G_FX1), u.rect(V + G_FX2)))
check("\"...\" under them: stock's spare buttons, label exactly three dots, font 5, ids 0x7e6 / 0x7e7, (1,1) / (288,1) 30 x 54, "
      "children of the view",
      [u.text(d) for d in (d1, d2)] == ["...", "..."] and [u.e.r32(d + 0x14) for d in (d1, d2)] == [0x7E6, 0x7E7]
      and [u.rect(d) for d in (d1, d2)] == [(1, 1, 30, 54), (288, 1, 30, 54)] and {d1, d2} <= set(kids),
      ([u.text(d) for d in (d1, d2)], [hex(u.e.r32(d + 0x14)) for d in (d1, d2)], [u.rect(d) for d in (d1, d2)]))
u.uc.mem_write(V + 0x28E0, b"\0")                  # no pad picked (as after an FX cell press)
u.press(d1)
nothing = (u.screen(), u.e.r8(u.M + 0x9E50))
u.pick(0, 2)
shown = [u.e.r8(d + 0x30) for d in (d1, d2)]
check("...always shown (no hole in the column); with no pad picked a press does nothing (still the grid); a pad picked "
      "(stock's flag + 0x28e0)", nothing[0] == 0x30 and u.e.r8(V + 0x28E0) == 1 and shown == [0, 0], (nothing, shown))

# "..." under FX 2 with pad (0,2) picked and (0,0) the app's selected pad
u.sel(0, 0)
u.press(d2)
M = u.M
title = u.text(M + 0x510)
check("\"...\" opens stock's MOD page (screen 0x13) for the PICKED pad (0,2) and FX 2 Send: pad, target, title",
      u.screen() == 0x13 and u.e.r16(M + 0x9E4C) == 0x02 and u.e.r16(M + 0x9E50) == 0xDA and u.e.r16(M + 0x500) == 0x02
      and title.startswith("MOD: FX2 Send"), (hex(u.screen()), hex(u.e.r16(M + 0x9E4C)), hex(u.e.r16(M + 0x9E50)), title))
u.press(M + 0x9E54)                                 # stock's Learn
u.cc(4, 21, 90)                                     # CC 21 on channel 5
got = [m for m in u.mods(0, 2) if m[2] == 0xDA]
check("stock's Learn there puts the CC slot on the picked pad's FX 2 (CC 21, channel 5); the selected pad keeps its own",
      got == [(1000, 0x8000 | 4 << 7 | 21, 0xDA, 0)] and [m for m in u.mods(0, 0) if m[2] == 0xDA] == [], (got, u.mods(0, 0)))
fxs = (u.e.r32(u.master() + J3_PTR) & 0xFFFFFFFF) + J3_FXS
check("...the learned slot counts at once (the MOD page's pad is read every frame: the CC bit of (0,2) FX 2), and the "
      "CC Learn heard does not move the fader (a new CC's value is not a move)",
      u.e.r32(fxs + 4) >> 5 & 1 and u.get(0, 2, 0xDA) == 0, (hex(u.e.r32(fxs + 4) & 0xFFFFFFFF), u.get(0, 2, 0xDA)))
check("BACK from it -> the FX grid", u.button(7) == 0x30)
u.pick(0, 1)
u.press(V + G_DOTS1)
check("...and \"...\" under FX 1 for pad (0,1): FX1 Send, its LFO / CC rows from the pad's own slots",
      u.screen() == 0x13 and u.e.r16(M + 0x9E4C) == 0x01 and u.e.r16(M + 0x9E50) == 0xD9 and u.text(M + 0x510).startswith("MOD: FX1 Send"),
      (hex(u.e.r16(M + 0x9E4C)), hex(u.e.r16(M + 0x9E50)), u.text(M + 0x510)))
u.button(7)

# ---- LFO 2 / 3 on a send: the gain stock's mix gets, block by block ----
ms = u.master()
ev = []
FX1_SITES, FX2_SITES = (0x0805AA46, 0x08068C08), (0x0805AA2E, 0x08068BB4)   # the four calls' return addresses


def lfo_val(p, k):
    return f32(u.e.r32(ms + LFO_STATE + 24 + (p * 2 + k) * 28 + 4))


def body(uc, a, sz, d):
    r3, pad = uc.reg_read(UC_ARM_REG_R3) & 0xFFFFFFFF, uc.reg_read(UC_ARM_REG_R2) & 0xFFFFFFFF
    pid = u.e.r32(pad + 0x18) & 0xFFFF
    p = ((pid >> 8) & 3) * 4 + (pid & 3)
    ev.append(("b", p, r3 - pad in (0x55C, 0xB88), f32(uc.reg_read(UC_ARM_REG_S0)), lfo_val(p, 0), lfo_val(p, 1),
               lfo1(pad, p)))


def lfo1(pad, p):
    """stock's LFO 1 of a Sample pad's newest note: pad + 0x2c the voice, its + 4 the pad's id, + 0x2c its stage, + 0x524"""
    v, pool = u.e.r32(pad + 0x2C) & 0xFFFFFFFF, u.e.r32(pad + 0x24) & 0xFFFFFFFF
    ok = pool <= v < pool + 32 * 0x540 and u.e.r8(v + 0x2C) and u.e.r32(v + 4) & 0xFFFFFFFF == u.e.r32(pad + 0x18) & 0xFFFFFFFF
    return f32(u.e.r32(v + 0x524)) if ok else 0.0


def mixed(uc, a, sz, d):
    ev.append(("m", f32(uc.reg_read(UC_ARM_REG_S0)), uc.reg_read(UC_ARM_REG_LR) & 0xFFFFFFFE))


hb = u.uc.hook_add(UC_HOOK_CODE, body, begin=u.e.sym["fxs_mix"] & ~1, end=u.e.sym["fxs_mix"] & ~1)
hm = u.uc.hook_add(UC_HOOK_CODE, mixed, begin=MIX, end=MIX)
for (r, c) in ((0, 0), (0, 1), (1, 0)):
    u.s.pad_msg(0x42, r, c, 60, 100)
u.steps(40)
u.uc.hook_del(hb)
u.uc.hook_del(hm)
bad, seen, closed, sites, l1 = [], {}, 0, set(), []
for i, x in enumerate(ev):
    if x[0] != "b":
        continue
    _, p, send, g, v2, v3, v1 = x
    nxt = ev[i + 1] if i + 1 < len(ev) and ev[i + 1][0] == "m" and ev[i + 1][2] in (FX2_SITES if send else FX1_SITES) else None
    want = g * 10 ** (800 * v2 / 500) if (p, send) == (0, False) else g * 10 ** ((400 * v1 - 300 * v3) / 500) if (p, send) == (4, False) else g
    if (p, send) == (4, False):
        l1.append(v1)
    want = min(want, 1.0)
    seen.setdefault((p, send), []).append(want)
    if nxt:
        sites.add(nxt[2])
    if want < 0.0099:
        closed += 1
        if nxt:
            bad.append(("mixed while closed", p, round(want, 5), round(nxt[1], 5)))
    elif want > 0.0101 and not (nxt and abs(nxt[1] - want) <= 0.004 * want):
        bad.append((p, send, round(want, 5), nxt and round(nxt[1], 5)))
spread = {k: (round(min(v), 4), round(max(v), 4)) for k, v in seen.items()}
check("LFO 2 on pad (0,0)'s FX 1 (fader 500, Amount 80 %): every block stock's mix gets the fader's gain x "
      "10^(Amount x LFO / 500), at most 1, and nothing at x <= 0; pad (1,0)'s FX 1: LFO 1 (stock's, its newest note's, +40 %) "
      "and LFO 3 (-30 %) added up; "
      f"gains seen {spread}",
      not bad and spread.get((0, False), (1, 1))[0] < 0.0099 and spread.get((0, False), (0, 0))[1] > 0.5
      and spread.get((4, False), (1, 1))[0] < spread.get((4, False), (0, 0))[1] and closed > 0
      and len({round(x, 3) for x in l1}) > 5
      and sites >= {0x0805AA46}, (bad[:4], sorted(hex(x) for x in sites)))
check("...a send with no slot (pad (0,1) FX 1, fader 1000) reaches stock's mix with stock's gain 1.0, bit for bit",
      seen.get((1, False)) and all(w == 1.0 for w in seen[1, False]), seen.get((1, False), [])[:3])
v3 = lfo_val(4, 1)
ACT = u.master() + LFO_STATE + 8
u.uc.mem_write(ACT, struct.pack("<I", u.e.r32(ACT) & ~(1 << 9) & 0xFFFFFFFF))   # pad 4's LFO 3 not in use: the send alone
cb = class_b(u)                                                                 # marks it (a Clip pad's routes do not)
want = min(0.5 * 10 ** ((400 * 0.25 - 300 * v3) / 500), 1.0)
check(f"the Clip / Slicer send sites (r3 = pad + 0xb84 / 0xb88): pad (1,0)'s FX 1 from LFO 1 (the pad's own, + 0x38c: 0.25) "
      f"at +40 % and LFO 3 at -30 % (LFO {v3:+.3f}) "
      f"-> {want:.4f}, its FX 2 (no slot) stock's 0.5", cb[0][0] and cb[1] == (True, 0.5) and cb[0][1] is not None
      and abs(cb[0][1] - want) <= 0.004 * want, cb)
act = u.e.r32(ms + LFO_STATE + 8) & 0xFFFFFFFF
check("...and the LFOs a send uses are worked out (lfo.c's active bits: pad 0 LFO 2, pad 4 LFO 3)",
      act & (1 << 0) and act & (1 << 9), hex(act))

# ---- CC on a send: the fader moves through stock's set path ----
u.screen_to(0x30)
u.pick(0, 1)
bar = V + G_BAR2
vals, bars = [], []
for v in (127, 0, 64):
    u.cc(0, 74, v)
    u.steps(3)
    vals.append(u.get(0, 1, 0xDA))
    bars.append(u.e.r32(bar + 0x50))
check("CC 74 (channel 1) on pad (0,1)'s FX 2 moves its fader: CC 127 -> 1000, 0 -> 0, 64 -> 504 (stock's set path: the store)",
      vals == [1000, 0, 504], vals)
check("...and the grid's FX 2 send bar follows it live: 109 / 0 / 54 px of 109", bars == [109, 0, 54], bars)
u.cc(1, 74, 10)
u.cc(0, 75, 10)
check("...a CC on another channel or number moves nothing", u.get(0, 1, 0xDA) == 504, u.get(0, 1, 0xDA))
u.cc(4, 21, 30)
check("...the CC learned on (0,2)'s FX 2 (CC 21, channel 5) moves that fader: 30 -> 236", u.get(0, 2, 0xDA) == 236,
      u.get(0, 2, 0xDA))
u.amsg(0, 1, 0xDA, 200)
u.steps(6)
kept = u.get(0, 1, 0xDA)
u.cc(0, 74, 127)
check("...a fader moved by hand after a CC stays where it was put (an unchanged CC is not set again), the next CC moves it",
      (kept, u.get(0, 1, 0xDA)) == (200, 1000), (kept, u.get(0, 1, 0xDA)))
u.cc(0, 74, 0)
rec2 = {}
hm = mix_rec(u, rec2)
u.s.pad_msg(0x42, 0, 1, 62, 100)
u.steps(4)
n0 = len([x for x in rec2.get("calls", []) if x[3] == 0x0805AA2E])
u.cc(0, 74, 100)
u.steps(4)
u.uc.hook_del(hm)
n1 = len([x for x in rec2.get("calls", []) if x[3] == 0x0805AA2E]) - n0
check("...a send at 0 opens: stock mixes FX 2 of pad (0,1) only once the CC has moved it", n0 == 0 and n1 > 0, (n0, n1))


# ======================================================================================================== FX 3 / FX 4
P3, P4, ROW3, ROW4 = 0x14E, 0x14F, APP + 0x2FC0 + 3 * 0x18, APP + 0x2FC0 + 4 * 0x18
check("a preset's <modsource dest=\"fx3send\"> loads onto the pad through stock's loader (bank 2 registers fx3send / "
      "fx4send): pad (0,1) LFO 2 at 80 %, pad (0,2) LFO 3 at 100 %",
      [m for m in u.mods(0, 1) if m[2] == P3] == [(800, 5, P3, 0)] and [m for m in u.mods(0, 2) if m[2] == P3] == [(1000, 6, P3, 0)],
      (u.mods(0, 1), u.mods(0, 2)))
u.screen_to(0x30)
u.button(0xF9, 4)                                   # FX on the grid: its FX 3 / FX 4 page
u.pick(0, 2)
u.press(V + G_DOTS1)
m3 = (u.screen(), u.e.r16(M + 0x9E4C), u.e.r16(M + 0x9E50), u.text(M + 0x510))
back = u.button(7)
page2 = (u.e.r16(V + G_FX1 + 0x38), u.e.r16(V + G_FX2 + 0x38))
check("FX 3 / FX 4 page: \"...\" under FX 3 opens stock's MOD page for the picked pad (0,2) on its FX 3 send (0x14e, "
      "\"MOD: FX3 Send\"); BACK -> the FX 3 / FX 4 page again",
      m3[:3] == (0x13, 0x02, P3) and m3[3].startswith("MOD: FX3 Send") and back == 0x30 and page2 == (0x330, 0x340),
      (m3, hex(back), page2))
u.pick(0, 2)
u.press(V + G_DOTS2)
m4 = (u.screen(), u.e.r16(M + 0x9E4C), u.e.r16(M + 0x9E50), u.text(M + 0x510))
u.press(M + 0x9E54)                                 # stock's Learn
u.cc(5, 22, 90)                                     # CC 22 on channel 6
got = [m for m in u.mods(0, 2) if m[2] == P4]
check("...\"...\" under FX 4: FX 4 Send (0x14f, \"MOD: FX4 Send\"); stock's Learn puts the CC slot there (CC 22, channel 6), "
      "the Learn's own CC moves nothing", m4[:3] == (0x13, 0x02, P4) and m4[3].startswith("MOD: FX4 Send")
      and got == [(1000, 0x8000 | 5 << 7 | 22, P4, 0)] and u.s.setting(ROW4, 0x152) == 0,
      (m4, got, u.s.setting(ROW4, 0x152)))
u.button(7)
u.pick(0, 2)
vals, bars = [], []
for v in (127, 0, 64):
    u.cc(5, 22, v)
    u.steps(3)
    vals.append(u.s.setting(ROW4, 0x152))
    bars.append(u.e.r32(V + G_BAR2 + 0x50))
check("...the CC moves pad (0,2)'s FX 4 send (row 4's 0x152, stock's set path): 127 -> 1000, 0 -> 0, 64 -> 504, and "
      "the page's FX 4 bar with it (109 / 0 / 54 px); its FX 3 send stays 0",
      vals == [1000, 0, 504] and bars == [109, 0, 54] and u.s.setting(ROW3, 0x152) == 0, (vals, bars))

# LFO 2 on pad (0,1)'s FX 3, fader 600: fxs_mod34's gain per call against the LFO at that moment
u.amsg(0x33, 0, 0x151, 600)                         # row 3 (ref 0x330): pad (0,1)'s FX 3 send
u.amsg(0, 1, 0x1A9, 4)
u.amsg(0, 1, 0x1AA, 14)
u.steps(20)
MOD34 = u.e.sym["fxs_mod34"] & ~1
calls, rets, lrs = [], [], set()
mst = u.master()


def lfo1_of(pad):                                   # fxsend.c lfo1_of, a Sample / Multi pad: its newest note's LFO 1
    v, pool = u.e.r32(pad + 0x2C) & 0xFFFFFFFF, u.e.r32(pad + 0x24) & 0xFFFFFFFF
    ok = pool <= v < pool + 32 * 0x540 and u.e.r8(v + 0x2C) and u.e.r32(v + 4) & 0xFFFFFFFF == u.e.r32(pad + 0x18) & 0xFFFFFFFF
    return f32(u.e.r32(v + 0x524)) if ok else 0.0


def m34_in(uc, a, sz, d):
    b, pad = uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF
    lrs.add(uc.reg_read(UC_ARM_REG_LR) & 0xFFFFFFFE)
    p = b >> 1
    calls.append((b, f32(uc.reg_read(UC_ARM_REG_S0)), f32(u.e.r32(mst + LFO_STATE + 24 + (p * 2) * 28 + 4)),
                  uc.reg_read(UC_ARM_REG_R2), f32(u.e.r32(mst + LFO_STATE + 24 + (p * 2 + 1) * 28 + 4)), lfo1_of(pad)))


hi = u.uc.hook_add(UC_HOOK_CODE, m34_in, begin=MOD34, end=MOD34)
for (r, c) in ((0, 1), (0, 2)):
    u.s.pad_msg(0x42, r, c, 60, 100)
u.steps(4)
calls.clear()
hr = [u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: rets.append(f32(uc.reg_read(UC_ARM_REG_S0))), begin=x, end=x) for x in lrs]
st34 = {"on": 0, "n": 0}


def m34_cost(uc, a, sz, d):
    if a == MOD34:
        st34["on"] = 1
    elif a in lrs:
        st34["on"] = 0
    if st34["on"]:
        st34["n"] += 1


hc = u.uc.hook_add(UC_HOOK_CODE, m34_cost)
u.steps(30)
for x in [hi, hc] + hr:
    u.uc.hook_del(x)
bad34, closed34, seen34, at0 = [], 0, [], {4: [0, 0, 0], 8: [0, 0, 0]}
for (b, g, v2, cls, v3, v1), out in zip(calls, rets):
    if b == 2:
        want = min(g * 10 ** (800 * v2 / 500), 1.0)
    elif b in at0:                                  # 2.7: at fader 0, the bar position Amount x LFO (base 10^-2)
        y = 1000 * v3 if b == 4 else 400 * v1       # (0,2): LFO 3 at 100 %; (1,0): LFO 1 at 40 %
        want = min(0.01 * 10 ** (y / 500), 1.0)
        at0[b][0] += 1
        at0[b][1 if want > 0.01 else 2] += 1
        if 0 < y < 2 and out in (0.0, want):        # (the edge: exp2_f's 0.3 % may close it or not)
            continue
    else:
        want = g
    want = 0.0 if want <= 0.01 else want
    seen34.append(want) if b == 2 else None
    closed34 += want == 0.0 and b == 2
    if abs(out - want) > 0.004 * want + 1e-9 or cls != 0:
        bad34.append((b, round(g, 4), round(want, 5), round(out, 5), cls))
g600 = 10 ** (2 * (600 / 1000 - 1))
check(f"LFO 2 on pad (0,1)'s FX 3 (fader 600: {g600:.4f}, 80 %): fx34's send mix gets the fader's gain x "
      f"10^(Amount x LFO / 500), at most 1, 0 (not mixed) at x <= 0, every block ({len(seen34)} blocks: "
      f"{min(seen34, default=0):.4f} .. {max(seen34, default=0):.4f}); pad (0,2)'s FX 3 (LFO 3, 100 %) and pad (1,0)'s "
      f"(LFO 1, 40 %) at fader 0: the gain at the bar position Amount x LFO, 0 where that is <= 0 (2.7); pad (0,2)'s FX 4 "
      f"(no LFO) not asked (2.5: fx34.c calls fxs_mod34 only for a send with an LFO / SEQ slot; 2.4 called it for every "
      f"send, which handed the fader's gain back)",
      len(calls) == len(rets) and seen34 and not bad34 and closed34 > 0 and max(seen34) > 2 * g600
      and {b for b, *_ in calls} == {2, 4, 8} and all(abs(g - g600) < 1e-4 for b, g, *_ in calls if b == 2)
      and all(g == 0.0 for b, g, *_ in calls if b in at0),
      (len(calls), len(rets), bad34[:4], {b for b, *_ in calls}))
check(f"...pad (0,2)'s FX 3 at fader 0 with an LFO 3 slot and pad (1,0)'s with an LFO 1 slot are no longer closed by "
      f"their fader (2.7): asked every block with the fader's 0, the gain at the bar position Amount x LFO, opened where "
      f"it is > 0 ((1,0)'s LFO 1: {at0[8][1]} blocks), closed where it is <= 0 ((0,2)'s LFO 3, at its default, stays <= 0 "
      f"here: {at0[4][2]} blocks; (1,0): {at0[8][2]})",
      at0[4][0] == len(seen34) and at0[8][0] == len(seen34) and at0[8][1] > 0 and not bad34
      and u.s.setting(ROW3, 0x152) == 0, at0)
per34 = st34["n"] / max(len(calls), 1)
nmod = len({b for b, *_ in calls})
print(f"  cost: {per34:.0f} instructions a modulated FX 3 / FX 4 send (fxs_mod34), {len(calls) / 30:.1f} a frame "
      f"({nmod} modulated sends)")
check("...the cost: at most 170 instructions a modulated send (fxs_mod34; 2.4's 99 a call averaged in the calls for sends "
      "without a slot, which 2.5 no longer makes), at most 0.7 calls a frame per modulated send here (2.4: 1.1)",
      0 < per34 <= 170 and len(calls) / 30 / max(nmod, 1) <= 0.7, (per34, len(calls) / 30, nmod))

# LFO 1 on a Clip / Slicer pad's FX 3 (pad (1,0), +40 %): fx34_mix_b2's call site tells the pad's kind (@0x08068c0e:
# Clip / Slicer, its own LFO 1 at + 0x38c); an Amount edited in place (the MOD page's knob)
# counts once the pad is read again; an LFO 2 taken off a pad's FX 3 stops being worked out (lfo_release)
u.amsg(0x33, 0, 0x154, 600)                          # row 3: pad (1,0)'s FX 3 send
u.steps(20)
P0 = u.e.r32(0x2400A9C0 + 0x9A74) + 0x12810                   # the pads (ccvis.c engine_pad0)
for _ in range(4):
    P0 = (u.e.r32(P0) & 0xFFFFFFFF) + 0x10
P0 -= 0x10
P10 = next(a for a in (P0 + i * 0x1390 for i in range(16)) if u.e.r32(a + 0x18) & 0xFFFF == 0x100)
keep38 = bytes(u.uc.mem_read(P10 + 0x388, 8))
BUF, SRCB, DSTB = SCRATCH + 0xA00, SCRATCH + 0x900, SCRATCH + 0x940
u.uc.mem_write(BUF, struct.pack("<64f", *([0.25] * 64)))
kinds = {}
for site in (0x08068C0E,):                          # (Sample / Multi: class 0, checked above)
    seen = []
    hk = u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: seen.append((uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2))),
                       begin=MOD34, end=MOD34)
    u.uc.mem_write(SRCB, struct.pack("<IIIIBBH", 32, 32, BUF, BUF, 0, 0, 0))
    u.uc.mem_write(DSTB, struct.pack("<IIIIBBH", 32, 32, BUF + 0x100, BUF + 0x100, 0, 0, 0))
    u.uc.reg_write(UC_ARM_REG_R4, P10)
    ok = u.s.b.run(site, site + 4, u.s.audio_sp - 0x40, 2_000_000, "audio", (DSTB, SRCB))
    u.uc.hook_del(hk)
    kinds[site] = (ok, seen)


def m34_direct(g=0.5):
    u.uc.mem_write(P10 + 0x38C, struct.pack("<f", 0.25))   # the Clip / Slicer pad's own LFO 1
    u.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", g))[0])
    ok = u.s.b.run(MOD34, RET, u.s.audio_sp - 0x40, 2_000_000, "audio", (P10, 8, 1))
    return f32(u.uc.reg_read(UC_ARM_REG_S0)) if ok else None


CL10 = APP + 0x1840 + 0xF0
EP10 = u.e.r32(CL10 + 0x10) & 0xFFFFFFFF
i3 = next(i for i in range(u.e.r16(CL10 + 0x14)) if u.e.r16(EP10 + 12 * i + 6) == P3)
g40 = m34_direct()
u.uc.mem_write(EP10 + 12 * i3, struct.pack("<i", -500))       # its Amount turned to -50 % on the MOD page
u.steps(20)
g50 = m34_direct()
u.uc.mem_write(EP10 + 12 * i3, struct.pack("<i", 400))
u.uc.mem_write(P10 + 0x388, keep38)
u.amsg(0x33, 0, 0x154, 0)
u.steps(20)
check("FX 3 from LFO 1: fx34's mix tells a Clip / Slicer pad by its call site (@0x08068c0e -> class 1); "
      "pad (1,0)'s own LFO 1 (0.25) at +40 % -> 0.5 x 10^(0.2) = 0.7924, and once its Amount is turned to -50 % "
      "(in place, as the MOD page does) 0.5 x 10^(-0.25) = 0.2812",
      kinds[0x08068C0E] == (True, [(8, 1)]) and g40 is not None and abs(g40 - 0.7924) <= 0.004 * 0.7924
      and g50 is not None and abs(g50 - 0.2812) <= 0.004 * 0.2812,
      (kinds, g40, g50))
CL01, R1 = APP + 0x1840 + 0x30, ms + LFO_STATE + 24 + 32 * 28 + 32   # pad (0,1)'s cell; lfo.c's routes[1]
EP01 = u.e.r32(CL01 + 0x10) & 0xFFFFFFFF
i31 = next(i for i in range(u.e.r16(CL01 + 0x14)) if u.e.r16(EP01 + 12 * i + 6) == P3)
keep_e1, keep_r1, keep_act = bytes(u.uc.mem_read(EP01 + 12 * i31, 12)), bytes(u.uc.mem_read(R1, 32)), u.e.r32(ACT)
u.uc.mem_write(EP01 + 12 * i31 + 4, b"\0\0")                  # its LFO 2 slot on FX 3 set to "none"
for i in range(8):                                            # ... and lfo.c's route for it gone
    if u.e.r8(R1 + 4 * i + 3) == 5:
        u.uc.mem_write(R1 + 4 * i + 3, b"\0")
u.uc.mem_write(ACT, struct.pack("<I", u.e.r32(ACT) | 4))
u.steps(20)
act1 = u.e.r32(ACT) & 4
u.uc.mem_write(EP01 + 12 * i31, keep_e1)
u.uc.mem_write(R1, keep_r1)
u.uc.mem_write(ACT, struct.pack("<I", keep_act & 0xFFFFFFFF))
u.steps(20)
check("...an LFO 2 taken off pad (0,1)'s FX 3: no longer worked out once the pad is read (lfo.c's active bit 2 clear)",
      not act1, hex(u.e.r32(ACT) & 0xFFFFFFFF))

u.screen_to(0x30)

# ---- an LFO taken off a send while the pad plays, the one-pad-a-frame read behind (a paste, a clear): lfo.c's route
# goes (what lfo_route does on the engine's command), the send's summary still has it for a few blocks, so fxs_mix marks
# the LFO in use again; once the read reaches the pad the LFO must stop being worked out (lfo.c: unrouted, no CPU) ----
CL0, R0 = APP + 0x1840, ms + LFO_STATE + 24 + 32 * 28           # pad (0,0)'s cell; lfo.c's routes[0]
keep_n, keep_r = bytes(u.uc.mem_read(CL0 + 0x14, 2)), bytes(u.uc.mem_read(R0, 4))
u.s.pad_msg(0x42, 0, 0, 60, 100)
u.steps(2)
u.uc.mem_write(CL0 + 0x14, b"\0\0")                          # the slot gone from the pad's settings
u.uc.mem_write(R0 + 3, b"\0")                                 # ... and from lfo.c's routes, its flag cleared
u.uc.mem_write(ACT, struct.pack("<I", u.e.r32(ACT) & ~1 & 0xFFFFFFFF))
for _ in range(3):
    assert u.s.audio_block(), u.s.b.crashes
again = u.e.r32(ACT) & 1
u.steps(20)
check("an LFO 2 taken off pad (0,0)'s FX 1 while it plays: marked in use again by the stale summary, then no longer "
      "worked out once the pad is read (lfo.c's active bit 0 clear)", again == 1 and not u.e.r32(ACT) & 1,
      (again, hex(u.e.r32(ACT) & 0xFFFFFFFF)))
u.uc.mem_write(CL0 + 0x14, keep_n)
u.uc.mem_write(R0, keep_r)
u.steps(20)
u.uc.mem_write(R0 + 4, struct.pack("<HBB", 0x3C, 0, 5))       # LFO 2 also routed to another target (a recorded route)
u.uc.mem_write(ACT, struct.pack("<I", u.e.r32(ACT) | 1))
u.uc.mem_write(CL0 + 0x14, b"\0\0")
u.uc.mem_write(R0 + 3, b"\0")
u.steps(20)
check("...but an LFO 2 another route still uses stays worked out", u.e.r32(ACT) & 1, hex(u.e.r32(ACT) & 0xFFFFFFFF))
u.uc.mem_write(CL0 + 0x14, keep_n)
u.uc.mem_write(R0, keep_r + bytes(4))
u.steps(20)
EP = u.e.r32(CL0 + 0x10) & 0xFFFFFFFF                        # pad (0,0)'s slot: now LFO 3 on FX 2
keep_e = bytes(u.uc.mem_read(EP, 12))
u.uc.mem_write(EP, struct.pack("<iHHh", 800, 6, 0xDA, 0))
u.steps(20)
u.uc.mem_write(ACT, struct.pack("<I", u.e.r32(ACT) | 2))
u.uc.mem_write(CL0 + 0x14, b"\0\0")
u.steps(20)
check("...and an LFO 3 taken off FX 2 likewise (lfo.c's active bit 1 clear)", not u.e.r32(ACT) & 2,
      hex(u.e.r32(ACT) & 0xFFFFFFFF))
u.uc.mem_write(EP, keep_e)
u.uc.mem_write(CL0 + 0x14, keep_n)
u.steps(20)

# ---- the cost, counted: from a stub's entry to stock's mix (or back at the call site), and fxs_frame whole ----
stub = u.e.sym["fx_send"] & ~1
frame = u.e.sym["fxs_frame"] & ~1
st = {"on": None, "ret": 0, "audio": 0, "gui": 0, "calls": 0}


def counter(uc, a, sz, d):
    if st["on"]:
        if a == MIX or a == st["ret"]:
            st["on"] = None
        else:
            st[st["on"]] += 1
            return
    if a == stub:
        st["on"], st["ret"] = "audio", uc.reg_read(UC_ARM_REG_LR) & 0xFFFFFFFE
        st["calls"] += 1
        st["audio"] += 1
    elif a == frame:
        st["on"], st["ret"] = "gui", uc.reg_read(UC_ARM_REG_LR) & 0xFFFFFFFE
        st["gui"] += 1


for (r, c) in ((0, 0), (0, 1), (1, 0)):                        # notes sounding again (the ones above have ended)
    u.s.pad_msg(0x42, r, c, 60, 100)
u.steps(2)
hc = u.uc.hook_add(UC_HOOK_CODE, counter)
blocks0 = u.s.blocks
for _ in range(16):
    assert u.s.audio_block() and u.s.disk_step() and u.s.gui_frame()
nblk = u.s.blocks - blocks0
u.uc.hook_del(hc)
per_blk, per_frame, per_call = st["audio"] / nblk, st["gui"] / 16, st["audio"] / max(st["calls"], 1)
print(f"  cost: {per_blk:.0f} instructions an audio block ({st['calls'] / nblk:.1f} send mixes a block, {per_call:.0f} each, "
      f"stub + dispatcher + b2_live + fxs_mix), {per_frame:.0f} a GUI frame (fxs_frame)")
check("the cost: at most 160 instructions a send mix (modulated or not) and 300 a GUI frame",
      per_call <= 160 and per_frame <= 300 and st["calls"] > 0, (per_call, per_frame))
# ---- saved and loaded again (last: the reload puts every setting back as saved) ----
# the app's block copied into the disk task's save block as stock's save does (FUN_08090a48: FUN_08090704(disk + 0x2c0,
# app)), which the writer prints
DISK = fwrig.DISK_OBJ
u.s.call(0x08090704, u.e.r32(DISK + 0x2C0) & 0xFFFFFFFF, APP + 0x1840)
u.uc.mem_write(SCRATCH + 0x100, b"0:/Projects/Boot/preset.xml\0")
ran, one = u.s.call(u.e.sym["savexml"], SCRATCH + 0x100, u.e.r32(DISK + 0x2B0) & 0xFFFFFFFF, u.e.r32(DISK + 0x2B4) & 0xFFFFFFFF,
                    u.e.r32(DISK + 0x2C0) & 0xFFFFFFFF, on="disk", count=2_000_000_000)
one = one == 1
xml = u.s.card.written.pop(b"0:/Projects/Boot/preset.xml", b"")
x = xml.decode("utf-8")
cell = {rc: re.search(rf'<cell row="{rc[0]}" column="{rc[1]}" layer="0"[^>]*>(.*?)</cell>', x, re.S) for rc in ((0, 1), (0, 2))}
check("saved: <modsource dest=\"fx3send\" src=\"lfo2\"> on pad (0,1), <modsource dest=\"fx4send\" src=\"midicc\" mchan=\"5\" "
      "ccnum=\"22\"> on pad (0,2) (stock's writer, by the registered names), row 4's fx34s3=\"504\"",
      ran and one and all(cell.values())
      and re.search(r'<modsource dest="fx3send" src="lfo2" slot="0" amount="800"/>', cell[0, 1].group(1))
      and re.search(r'<modsource dest="fx4send" src="midicc" mchan="5" ccnum="22" slot="0" amount="1000"/>', cell[0, 2].group(1))
      and re.search(r'<cell row="4"[^>]*>\s*<params [^>]*fx34s3="504"', x),
      [c.group(1)[-300:] if c else None for c in cell.values()])
assert u.s.request_load(xml)[0]
u.steps(60)
re3, re4, rv = [m for m in u.mods(0, 1) if m[2] == P3], [m for m in u.mods(0, 2) if m[2] == P4], u.s.setting(ROW4, 0x152)
u.cc(5, 22, 127)
u.steps(20)
u.cc(5, 22, 100)
u.steps(3)
check("...reloaded: the slots are back on the pads, the send at 504, and the CC moves it again (100 -> 787)",
      re3 == [(800, 5, P3, 0)] and re4 == [(1000, 0x8000 | 5 << 7 | 22, P4, 0)] and rv == 504
      and u.s.setting(ROW4, 0x152) == 787, (re3, re4, rv, u.s.setting(ROW4, 0x152)))
check("no crash", not u.s.b.crashes, u.s.b.crashes)
print(f"{fails} failed")
sys.exit(1 if fails else 0)
