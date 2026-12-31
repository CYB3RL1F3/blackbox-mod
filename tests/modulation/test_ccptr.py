"""How ccvis.c (bank 2, the GUI task) finds the engine's pads: engine_pad0(). Whole firmware under Unicorn (fwrig.Sim),
the audio task's stack pointer as on the unit: its entry (0x08043e64: push {r3, lr}) and FUN_08041470 (nine registers, 0x1c
bytes) put the audio block 0x48 below the stack's top; fwrig.py runs it 0x40 below. Flush-to-zero + default-NaN on.

WHY. Up to 2.6 ccvis.c read the pads' address at 0x2400a9c0 + 0x10810 = 0x2401b1d0: a word of the audio task's own stack
(on the unit a local of FUN_08062fe8, normally 0x2405ead8). On the unit it faulted (PC in srcs_get, BFAR 0x276bc201). At fwrig's depth every block happens to leave the right pointer
there, at the unit's another one (no Mod Wheel / MIDI Vol / MIDI Pan shown), and an interrupt taken in the block's last
returns leaves the registers of its frame there: anything.

Checked:
 1. THE CHAIN the accessor follows (the engine's pointer, its last sequence player, the stage after it, pad 0's Clip part)
    leads to the pads the ENGINE renders (r0 of their own render: 16 objects 0x1390 apart, by their ids); none of its words
    is in a task's stack; none is written after the boot: a project loaded, notes on a long pitched sample, a Granular pad
    and an Oscillator pad together, another project, an empty one (New), the first again.
 2. BEFORE THE FIRST AUDIO BLOCK (2.6's word still 0): ccv_heard follows Mod Wheel, MIDI Vol and MIDI Pan.
 3. THE SCREENS ARE RIGHT at the unit's depth: with the controllers moved, ccv_heard (the setting where nothing is heard) =
    the engine's own sums of the playing voice for Level, Pan and Res; Mod Wheel's values drawn in cyan (Main page, Mixer);
    2.7's grey needles and the grid's grey line there.
 4. GARBAGE IN THE AUDIO TASK'S STACK: its whole unused part filled with 0x276bc201 and 11 other values (0, odd, unmapped,
    peripherals, floats, pointers into SDRAM / D1 / flash) before a GUI frame, on every page that reaches the accessor (the
    pad view's pages, five kinds of pad, the Waveform screen, the Delay's, the Reverb's, FX 3's, a sequence's and its step
    screen, the Mixer, the FX grid), on a quiet frame and on one that rebuilds the page: no fault, and the clean frame's
    picture, state and redraw flags.
 5. NO TASK'S STACK IS READ: in all those frames no instruction of ccvis.c reads the audio or the disk task's stack.
 6. EACH LINK BROKEN in turn (0, odd, misaligned, 0x276bc201, outside each memory, another object): no fault, the
    controllers not followed; put back: followed again.
 7. COST: ccv_frame's instructions on a quiet frame of each page, held to 2.6's (measured on the 2.6 tree, its word holding
    the right pointer); the pages with 2.7's grey needles / line, which 2.6 has not, to the tree's before this + 16.
 8. Bank 2 erased (BBEXTRA.BIN never written): no instruction of ccvis.c runs, the pages draw over the same garbage.
NOT checked here: real interrupts, cycles, caches."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import struct
import time

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0

import fwrig

T0 = time.time()
FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    if not ok:
        FAILS.append(name)


APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
W, H = 320, 240
DMA2D, RAM = 0x52001000, 0x74000000
SURF, DC, BUF = RAM, RAM + 0x100, RAM + 0x1000
TAG_REF, TAG_MSG, MIDI_MGR = 0x080EAF38, 0x080CFBA4, 0x24002E88
ENG_AT, LAST_SEQ, NEXT = 0x2400A9C0 + 0x9A74, 0x12810, 0x10
VT_SEQ_OBJ, VT_CLIP, VT_PAD, PAD_RENDER = 0x080D0744, 0x080D0890, 0x080D06C8, 0x0805BB54
OLD_WORD = 0x2400A9C0 + 0x10810            # 2.6's: in the audio task's stack
GRID = 0x6BD40
POISON = (0x276BC201, 0xBBAE5BFE, 0xC01D7831, 0, 1, 0x3BDD2BC1, 0xFFFFF771, 0x40000000, 0xE000ED00, 0xC3FFFFF0, 0x24049918,
          0x080D0890)
# ccv_frame's instructions on a quiet frame per page, 2.6 (1a1c9c7), the right pointer in its word (COST_ONLY=1 DSP=0 there); a page not there
# has 2.7's grey needles / line (or its LFO page's signature): the 2.7 tree's own before this change (COST27), its word right too
COST26 = {"Main, CTRL slots": 297, "Pos": 297, "LFO+": 297, "Conf": 297, "Waveform": 340, "Main, CC slots": 218,
          "Main, no slot": 132, "FX 3": 207, "Sequence": 244, "Steps": 244, "Mixer": 1842}
COST27 = {"LFO": 377, "Main, Granular": 1568, "Gran": 1568, "Main, Clip": 620, "Main, Oscillator": 459,
          "Main, seven grey": 7340, "Delay": 646, "Reverb": 618, "FX grid": 484}

ms = lambda d, src, a, sl=0: f'<modsource dest="{d}" src="{src}" slot="{sl}" amount="{a}"/>'   # noqa: E731
mc = lambda d, cc, a, sl=0, ch=0: (f'<modsource dest="{d}" src="midicc" mchan="{ch}" ccnum="{cc}" slot="{sl}" '   # noqa: E731
                                  f'amount="{a}"/>')
SR = 48000
FR = SR * 6
LFO2 = [("lfo2wave", 4), ("lfo2rate", 8), ("lfo2trig", 0)]
CTRL = [ms("gaindb", "midivol", 1000), ms("panpos", "midipan", 500), ms("res", "modwheel", 300), mc("dualfilcutoff", 74, 1000)]
# (row, col): settings, slots, extra params, file
PADS = {
    (0, 0): ([("pitch", 7370), ("gaindb", -6000), ("dualfilcutoff", -300)], CTRL, "", "long.wav"),                    # a long sample, pitched
    (0, 1): ([("cellmode", 3), ("polymode", 2)] + LFO2, [ms("res", "lfo2", 600), ms("grainreadspeed", "lfo2", 400),
                                                       ms("lforate", "lfo2", 300)], "", "long.wav"),                 # Granular
    (0, 2): ([("cellmode", 1)] + LFO2, [ms("res", "lfo2", 600), ms("gaindb", "midivol", 1000)], "", "long.wav"),     # Clip
    (0, 3): ([("polymode", 2)], [ms("gaindb", "velocity", 400), ms("gaindb", "midivol", 1000, 1)], 'oscshape="1" ', None),   # Osc
    (1, 0): ([("fx1send", 500)] + LFO2, [ms("fx1send", "lfo2", 300)], "", "s.wav"),           # the grid's line
    (1, 1): ([], [mc("res", 71, 500), mc("dualfilcutoff", 74, 300)], "", "s.wav"),            # CC slots alone
    (1, 2): ([], [], "", "s.wav"),                                                          # none
    (1, 3): (LFO2 + [("lfo3wave", 4), ("lfo3rate", 6), ("lfowave", 4), ("lforate", 600)],
             [ms("res", "lfo2", 600), ms("dualfilcutoff", "env1", 500), ms("pitch", "lfo1", 500), ms("gaindb", "lfo3", 300),
              ms("envattack", "key", 300), ms("envdecay", "velocity", 400), ms("envrel", "lfo2", 200)], "", "s.wav"),   # seven grey
    (2, 0): ([("gaindb", -6000)], [ms("gaindb", "modwheel", -300), ms("panpos", "modwheel", 200)], "", "s.wav"),
}
FXC = {0: [mc("feedback", 41, 300, 0), ms("cutoff", "seq3g2", -200, 1)], 1: [ms("decay", "seq3g2", 200, 1)]}
PAGES = [("Main, CTRL slots", 0x00, 0x18), ("Pos", 0x00, 0x19), ("LFO", 0x00, 0x1A), ("LFO+", 0x00, 0x1B), ("Conf", 0x00, 0x1C),
         ("Waveform", 0x00, 0x06), ("Main, Granular", 0x01, 0x18), ("Gran", 0x01, 0x1B), ("Main, Clip", 0x02, 0x18),
         ("Main, Oscillator", 0x03, 0x18), ("Main, CC slots", 0x11, 0x18), ("Main, no slot", 0x12, 0x18), ("Main, seven grey", 0x13, 0x18), ("Delay", 0x300, 0x23),
         ("Reverb", 0x310, 0x23), ("FX 3", 0x330, 0x23), ("Sequence", 0x100, 0x1F), ("Steps", 0x100, 0x17), ("Mixer", 0x00, 0x2E),
         ("FX grid", 0x10, 0x30)]


def ccvis_range():
    m = re.search(r"\n \.text\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+) out/obj/ccvis\.o", open("out/cave.map").read())
    return (int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2), 16) - 1) if m else (1, 0)


def project(booted, pads, fx):
    x = booted.decode()
    for (r, c), (sets, mods, extra, fn) in pads.items():
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        prm = m.group(2)
        for k, v in sets:
            prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
            if not n:
                prm = f'{k}="{v}" ' + prm
        x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="{chr(92) * 2 + "Kit" + chr(92) * 2 + fn if fn else ""}" '
                                  f'type="{"sample" if fn else "samtempl"}">\n{m.group(1)}<params {extra}{prm}/>\n' +
                      "".join(f"{m.group(1)}{t}\n" for t in mods))
    for row, mods in fx.items():
        m = re.search(rf'<cell row="{row}" layer="3" type="[a-z]+">\n( *)<params [^\n]*/>\n', x)
        x = x.replace(m.group(0), m.group(0).replace('dealybeatsync="1"', 'dealybeatsync="0"') + "".join(m.group(1) + t + "\n" for t in mods))
    return x.encode()


class Unit:
    def __init__(self, b2live=True, dsp=8):
        s = self.s = fwrig.Sim(fwrig.IMAGE, b2live, {"long.wav": fwrig.wav16(FR, seed=3), "s.wav": fwrig.wav16(SR, seed=4)})
        assert s.ok, s.b.crashes
        s.audio_sp -= dsp                                  # the unit's depth: 0x48 below the top at the block's call
        e, uc = self.e, self.uc = s.e, s.uc
        self.real_ab = s.audio_block
        s.audio_block = self.audio_block
        self.paused = False
        self.stack = {}
        for i, h in enumerate(fwrig.THREAD_HANDLES):
            tcb = self.u32(h)
            name = {fwrig.GUI_TASK: "gui", 0x08043E65: "audio", fwrig.DISK_TASK: "disk"}[self.u32(fwrig.THREAD_DEFS + 0x14 * i + 4)]
            self.stack[name] = (self.u32(tcb + 0x30), ((self.u32(tcb) + 0x44) & ~7))
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 3)
        uc.mem_map(RAM, 0x40000)

    def audio_block(self, count=400_000_000):
        if self.paused:                                    # a GUI frame alone: the audio task asleep all through it
            return True
        self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
        return self.real_ab(count)

    def u32(self, a):
        return self.e.r32(a) & 0xFFFFFFFF

    def steps(self, n, gui=1):
        for k in range(n):
            assert self.s.step(gui=gui and k % gui == 0), self.s.b.crashes

    def load(self, xml, n=100):
        assert self.s.request_load(xml)[0]
        self.steps(n, gui=4)
        self.gui = self.u32(0x24002E6C)

    def store(self, r, c):
        return APP + 0x1840 + r * 0xF0 + c * 0x30

    def midi(self, *msgs):
        for data in msgs:
            head = self.u32(MIDI_MGR + 0x204)
            for k, byte in enumerate(data):
                self.uc.mem_write(MIDI_MGR + ((head + k) & 0x1FF), bytes([byte]))
            self.e.w32(MIDI_MGR + 0x204, head + len(data))

    def app_msg(self, kind, cell, a=0, b=0, c=0):
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", kind, 0, TAG_MSG, cell, 0, a, b, c))
        return self.s.call(0x080A1718, APP, SCRATCH + 0x7C0)

    def screen(self, ref, n, frames=4):
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, ref))
        self.uc.mem_write(APP + 0x28, struct.pack("<H", ref))
        self.s.call(0x0809EAEC, APP, n, 0, 0)
        self.steps(frames)
        if n == 0x30:                                      # the FX grid: the pad picked, its cell pressed
            V = self.gui + GRID
            self.steps(30)
            self.uc.mem_write(SCRATCH + 0x7A0, struct.pack("<HHIHHiii", 3, 0, 0, ref, 0, 0, 0, 0))
            assert self.s.call(self.u32(self.u32(V) + 0x30) & ~1, V, SCRATCH + 0x7A0)[0]
            self.steps(2)

    def view(self):
        return self.u32(self.gui + 0x2B4)

    def _dma2d_cr(self, uc, access, addr, size, value, _):
        cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
        if cr & 1:
            uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    def _dma2d(self, uc, access, addr, size, value, _):
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]  # noqa: E731
        if (value >> 16) & 7 == 3:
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
        ok, _ = self.s.call(0x080AB5B8, self.gui + 0x280, DC)
        return ok, bytes(uc.mem_read(BUF, W * H))

    def labels(self):
        out = set()

        def hook(uc, a, sz, _):
            lab = uc.reg_read(UC_ARM_REG_R0)
            out.add((bytes(uc.mem_read(lab + 0x31, 0x20)).split(b"\0")[0].decode("latin-1"), uc.mem_read(lab + 0x53, 1)[0]))
        hs = [self.uc.hook_add(UC_HOOK_CODE, hook, begin=a, end=a) for a in (0x080C3D2C, 0x080C3FC6)]
        for p in ((1, 0), (0, 1)):
            assert self.draw(*p)[0], self.s.b.crashes
        for h in hs:
            self.uc.hook_del(h)
        return out

    def poison(self, v):
        """the audio task's whole unused stack (asleep, or between blocks: below its loop's frame) = v"""
        lo, top = self.stack["audio"]
        hi = top - 0x48
        self.uc.mem_write(lo, struct.pack("<I", v & 0xFFFFFFFF) * ((hi - lo) // 4))

    def frozen(self):
        """all a GUI frame (and this file's draws) writes while the other tasks sleep: DTCM, D1, and the 4 KB blocks of the
        SDRAM and of D2 one such frame, rebuilt and quiet, is seen to write"""
        pages = set()
        hs = [self.uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc, acc, a, sz, v, x: pages.update((a >> 12, a + sz - 1 >> 12)), begin=lo,
                               end=hi) for lo, hi in ((0x30000000, 0x30047FFF), (0xC0000000, 0xC3FFFFFF))]
        for sig in (0x5A5A5A5A, None):
            if sig:
                self.e.w32(self.ccv(), sig)
            if not (self.s.call(self.e.sym["ccv_frame"] & ~1)[0] and self.s.gui_frame() and self.draw(0, 1)[0] and self.draw(1, 0)[0]):
                break                                        # (a tree that faults: the frames below say so)
        for h in hs:
            self.uc.hook_del(h)
        areas = [(0x20000000, 0x20000), (0x24000000, 0x80000)] + [(p << 12, 0x1000) for p in sorted(pages)]
        return [(a, bytes(self.uc.mem_read(a, n))) for a, n in areas], dict(self.s.tasks["gui"]), self.s.b.ticks

    def thaw(self, k):
        for a, b in k[0]:
            self.uc.mem_write(a, b)
        self.s.tasks["gui"], self.s.b.ticks = dict(k[1]), k[2]

    def ccv(self):
        """struct ccv in the J3 block (+ 0x20)"""
        if not hasattr(self, "_j"):
            self._j = self.s.call(self.e.sym["j3_block_b2"] & ~1)[1] & 0xFFFFFFFF
        return self._j + 0x20

    def chain(self):
        a = [ENG_AT]
        a.append(self.u32(a[0]) + LAST_SEQ)
        for _ in range(3):
            a.append(self.u32(a[-1]) + NEXT)
        return a, self.u32(a[-1])


u = Unit(dsp=int(os.environ.get("DSP", "8")))
e, uc, s = u.e, u.uc, u.s
CCV = e.sym["ccv_frame"] & ~1
LO, HI = ccvis_range()
cc = lambda n, v, ch=0: bytes([0xB0 | ch, n, v])             # noqa: E731
f32w = lambda a, v: uc.mem_write(a, struct.pack("<f", v))    # noqa: E731



def cost():
    """ccv_frame's instructions (all it runs) on a quiet frame of each page: the middle of three"""
    out, cnt = {}, [0]
    for name, ref, scr in PAGES:
        u.screen(ref, scr)
        u.steps(3)
        r = []
        for _ in range(3):
            cnt[0] = 0
            h = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: cnt.__setitem__(0, cnt[0] + 1), begin=0x08000000, end=0x08200000)
            uc.ctl_flush_tb()
            assert s.call(CCV)[0]
            uc.hook_del(h)
            r.append(cnt[0])
        out[name] = sorted(r)[1]
    return out


if os.environ.get("COST_ONLY"):                              # COST26 / COST27, on their trees (DSP=0: the word right)
    s.settle(3)
    u.load(project(s.save_project()[2], PADS, FXC))
    print("COST", cost())
    sys.exit(0)

# ---------------------------------------------------------------- ccvis.c's reads in the other tasks' stacks
BADREAD = {}


def _rd(uc_, acc, a, sz, v, name):
    pc = uc_.reg_read(UC_ARM_REG_PC)
    if LO <= pc <= HI:
        BADREAD[(name, hex(a & ~3))] = BADREAD.get((name, hex(a & ~3)), 0) + 1


# ---------------------------------------------------------------- 1 + 2: the chain, before any audio block
words, P0 = u.chain()
WRITES = []
for a_ in words:
    uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc_, acc, a, sz, v, x: WRITES.append((s.b.stage, hex(a), hex(uc_.reg_read(UC_ARM_REG_PC)))),
                begin=a_, end=a_ + 3)
instack = [hex(a) for a in words for lo, hi in u.stack.values() if lo <= a < hi]
vts = [u.u32(u.u32(a)) for a in words[1:]]
check(f"the chain's words {[hex(a) for a in words]} lead to a sequence's player, a stage, pad 0's Clip part and its Sample part "
      f"({[hex(v) for v in vts]}) = {P0:#x}; none in a task's stack (gui, audio, disk: "
      f"{[(k, hex(a), hex(b)) for k, (a, b) in u.stack.items()]}); 2.6's word {OLD_WORD:#x} is",
      vts[0] == VT_SEQ_OBJ and vts[2:] == [VT_CLIP, VT_PAD] and not instack and
      u.stack["audio"][0] <= OLD_WORD < u.stack["audio"][1], (vts, instack))


def crafted(src, amount, pid, setting, pad):
    """ccv_heard for one slot (src -> pid) on engine pad `pad`: the heard value, None if nothing drives it, "FAULT" """
    uc.mem_write(SCRATCH + 0xC40, struct.pack("<iHHHH", amount, src, pid, 0, 0))
    uc.mem_write(SCRATCH + 0xC00, bytes(0x10) + struct.pack("<IH", SCRATCH + 0xC40, 1) + bytes(10))
    uc.mem_write(SCRATCH + 0x900, bytes(4))
    n = len(s.b.crashes)
    ok, got = s.call(e.sym["ccv_heard"] & ~1, SCRATCH + 0xC00, pad << 16 | pid, setting & 0xFFFFFFFF, SCRATCH + 0x900)
    if not ok:
        del s.b.crashes[n:]
        return "FAULT"
    return struct.unpack("<i", uc.mem_read(SCRATCH + 0x900, 4))[0] if got else None


def three():
    """Mod Wheel 0.25 -> Res 100 + 25 %, MIDI Vol -0.125 -> Level -6 dB - 8, MIDI Pan 0.5 -> Pan 0 + 100 %, on pads 0, 7, 15"""
    out = []
    for q in (0, 7, 15):
        P = P0 + q * 0x1390
        keep = {o: bytes(uc.mem_read(P + o, 4)) for o in (0x128, 0x130, 0x138)}
        for o, v in ((0x128, 0.25), (0x130, -0.125), (0x138, 0.5)):
            f32w(P + o, v)
        out.append((crafted(0x1A, 1000, 0x11, 100, q), crafted(0x1C, 1000, 0x04, -6000, q), crafted(0x1D, 1000, 0x62, 0, q)))
        for o, b in keep.items():
            uc.mem_write(P + o, b)
    return out


THREE = [(350, -14000, 1000)] * 3
got = three()
check(f"before the first audio block (0 so far: {s.blocks}; 2.6's word holds {u.u32(OLD_WORD):#x}): Mod Wheel, MIDI Vol and MIDI Pan "
      f"heard on pads 0, 7 and 15", got == THREE and s.blocks == 0, got)

# ---------------------------------------------------------------- 1: loads, notes, New; the pads the engine renders
s.settle(3)
ran, one, booted = s.save_project()
assert ran and one, "savexml"
XML = project(booted, PADS, FXC)
u.load(XML)
smv = e.sym["stepmod_value"] & ~1                            # MOD SEQ 3 at step 100, no other sequence
e.stubs[smv] = lambda: e.ret((2 << 8 | 100) if uc.reg_read(UC_ARM_REG_R0) == 3 else 0xFFFFFFFF)
SEEN, OLD = [], {}
hp = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: SEEN.append(uc_.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF), begin=PAD_RENDER, end=PAD_RENDER)


def play(n):
    for r, c, notes in ((0, 0, (60,)), (0, 1, (60, 64, 67)), (0, 3, (48, 55))):
        for nt in notes:
            s.pad_msg(0x42, r, c, nt, 110)
    for k in range(n):
        assert s.step(gui=k % 3 == 0), s.b.crashes
        v = u.u32(OLD_WORD)
        OLD[v] = OLD.get(v, 0) + 1


u.screen(0x00, 0x18)
play(60)
rend = sorted(set(SEEN))
uc.hook_del(hp)
check(f"the engine's own pad render gets the 16 pads the chain leads to ({P0:#x}, 0x1390 apart; each one's id its row and "
      f"column)", rend == [P0 + q * 0x1390 for q in range(16)] and
      all(u.u32(P0 + q * 0x1390 + 0x18) & 0xFFFF == (q & 3) << 8 | q >> 2 for q in range(16)), [hex(a) for a in rend][:4])

# ---------------------------------------------------------------- 3: right on the screen (before other projects: stock keeps
# an old project's slots where the new one names none, and the engine then sums them too)
for cell in (0x00, 0x20):
    u.app_msg(0x6E, cell, 0x6A, 1)                           # MIDI In channel 1
u.steps(2)
for m in (cc(7, 100), cc(10, 100), cc(1, 100)):
    u.midi(m)
    u.steps(2)
s.pad_msg(0x42, 0, 0, 60, 100)
u.steps(3)
f = lambda a: struct.unpack("<f", bytes(uc.mem_read(a, 4)))[0]      # noqa: E731
V = u.u32(P0 + 0x2C)
eng, gui = {}, {}
for pid, off in ((0x04, 0x150), (0x62, 0x184), (0x11, 0x334)):      # the playing voice's sums, as FUN_0806fb30 left them
    x = f(V + off + 0x30)
    eng[pid] = round(64000 * (x - 1)) if pid == 0x04 else round(1000 * x)
    st = u.store(0, 0)
    v = s.setting(st, pid)
    uc.mem_write(SCRATCH + 0x900, bytes(4))
    n = s.call(e.sym["ccv_heard"] & ~1, st, pid, v, SCRATCH + 0x900)[1]
    gui[pid] = e.r32(SCRATCH + 0x900) if n else v
    gui[pid] -= (gui[pid] >> 31 & 1) << 32
mw = f(P0 + 0x128)
check(f"Mod Wheel {mw:.3f}, MIDI Vol {f(P0 + 0x130):.3f}, MIDI Pan {f(P0 + 0x138):.3f} on a playing pad: ccvis.c's Level (mdB), Pan and "
      f"Res = the engine's own sums {eng}", 0.7 < mw < 0.8 and all(abs(eng[p] - gui[p]) <= 1 for p in eng), (gui, eng))
u.screen(0x00, 0x18)
lab = {t for t, c in u.labels() if c == 5}
res = f"{eng[0x11] / 10:.1f}%"
u.screen(0x20, 0x2E)
mx = {t for t, c in u.labels() if c == 5 and t}
lv = -6000 - 300 * 64 * mw
lvt = f"{'-' if lv < 0 else '+'}{int(abs(lv)) // 1000}.{int(abs(lv)) % 1000 // 100}"[:4]
check(f"drawn in cyan: Res {res} on that pad's Main page, pad (2,0)'s Level {lvt} (-6 dB, Mod Wheel x -30 %) on the Mixer",
      res in lab and lvt in mx, (sorted(lab), sorted(mx), lvt))

# ---------------------------------------------------------------- 1, on: other projects
u.load(project(booted, {(2, 3): PADS[(0, 1)], (3, 0): PADS[(0, 0)]}, {}), 60)      # another project
play(20)
u.load(booted, 60)                                           # an empty one: what New leaves
play(10)
u.load(XML)
play(40)
check(f"no word of the chain is written after the boot ({s.blocks} audio blocks, 4 project loads, a long pitched sample, a Granular "
      f"and an Oscillator pad playing together); it still leads to {P0:#x}", not WRITES and u.chain() == (words, P0), WRITES[:4])
print(f"     2.6's word after those blocks, at the unit's depth: { {hex(k): n for k, n in OLD.items()} }", flush=True)


def ccv_state():
    b = bytes(uc.mem_read(u.ccv(), 0x20))
    return dict(live=b[13], grey=b[16], mgrey=struct.unpack_from("<H", b, 22)[0])


GREY = {}
for name, ref, scr in PAGES:
    u.screen(ref, scr)
    for r, c, nt in ((0, 1, 60), (0, 2, 60), (0, 3, 60), (1, 0, 60), (1, 3, 72)):
        s.pad_msg(0x42, r, c, nt, 100)
    u.steps(4)
    GREY[name] = (ccv_state()["grey"], u.draw(0, 1)[1].count(b"\x16"))
want_g = {"Main, Granular", "Gran", "Main, Clip", "Main, Oscillator", "Main, seven grey", "Delay", "Reverb", "FX grid"}
check(f"at the unit's stack depth the grey needles and the grid's line are there (page: knobs' mask, grey pixels) {GREY}",
      {k for k, (g, n) in GREY.items() if g} == want_g and all(GREY[k][1] > 0 for k in ("Main, seven grey", "Main, Clip", "Reverb", "FX grid")), GREY)

# ---------------------------------------------------------------- 4 + 5: garbage in the audio task's stack
bad, frames = [], 0
# (watched only while the audio and disk tasks sleep: with a read hook on their stacks Unicorn hands them a MIDI byte as 0)
for name, ref, scr in PAGES:
    u.screen(ref, scr)
    u.steps(2)
    u.paused = True                                          # the audio task asleep all through: every frame the same
    WATCH = [uc.hook_add(UC_HOOK_MEM_READ, _rd, nm, begin=u.stack[nm][0], end=u.stack[nm][1] - 1) for nm in ("audio", "disk")]
    keep = u.frozen()
    for rebuild in (0, 1):
        clean = None
        vals = POISON if rebuild and name in ("Main, CTRL slots", "Main, Clip", "Reverb", "Mixer", "FX grid") else POISON[:4]
        for v in (None,) + vals:
            u.thaw(keep)                                      # the very same frame every time
            if v is not None:
                u.poison(v)
            if rebuild:                                       # another signature: the page's knobs looked at afresh
                e.w32(u.ccv(), 0x5A5A5A5A)
            n = len(s.b.crashes)
            got, ok = b"", s.call(CCV)[0] and s.gui_frame()
            for p in ((0, 1), (1, 0))[:1 + rebuild]:
                if ok:
                    ok, img = u.draw(*p)
                    got += img
            frames += 1
            if not ok or len(s.b.crashes) != n:
                bad.append((name, "rebuilt" if rebuild else "quiet", hex(v or 0), s.b.crashes[-1:]))
                break
            got += bytes(uc.mem_read(u.ccv(), 0x20)) + bytes(uc.mem_read(u.view(), 0x10200))
            clean = got if v is None else clean
            if got != clean:
                bad.append((name, "rebuilt" if rebuild else "quiet", hex(v), "differs",
                            [k for k in range(len(got)) if got[k] != clean[k]][:4]))
    u.thaw(keep)
    for h_ in WATCH:
        uc.hook_del(h_)
    u.paused = False
check(f"the audio task's unused stack filled with garbage ({len(POISON)} values, 0x276bc201 first), {len(PAGES)} pages, quiet and "
      f"rebuilt: {frames} frames, no fault, the picture, state and redraw flags of the clean frame", not bad, bad[:6])
check("no instruction of ccvis.c reads the audio or the disk task's stack in any of those frames", not BADREAD, dict(list(BADREAD.items())[:6]))

# ---------------------------------------------------------------- 6: each link broken
bad = []
for i, a in enumerate(words):
    keep = bytes(uc.mem_read(a, 4))
    for v in (0, 1, 0x276BC201, 0x276BC200, P0 + 2, 0x23FFFFFC, 0x2407FFFC, 0xC3FFFFFC, 0xC4000000, 0xC0000000, 0xFFFFFFFF, 0x40000000,
              u.u32(ENG_AT) if i else 0x24000000):
        e.w32(a, v)
        g = three()
        if any(x == "FAULT" for t in g for x in t) or (i < 4 and any(x is not None for t in g for x in t)):
            bad.append((i, hex(v), g[0]))
        if not s.call(CCV)[0]:
            bad.append((i, hex(v), "ccv_frame", s.b.crashes[-1:]))
    uc.mem_write(a, keep)
check("each link of the chain broken in turn (13 values each): no fault, nothing followed", not bad, bad[:5])
got = three()
check("... put back: followed again", got == THREE, got)

# ---------------------------------------------------------------- 7: cost
COST = cost()
print("     COST", COST, flush=True)
over = {k: (n, COST26.get(k), COST27.get(k)) for k, n in COST.items() if n > (COST26[k] if k in COST26 else COST27.get(k, 0) + 16)}
check(f"cost: ccv_frame on a quiet frame of each page, never above 2.6's (on the pages with 2.7's grey needles: the tree's before "
      f"this + 16) {COST}", not over and set(COST26) | set(COST27) == set(COST), over)

# ---------------------------------------------------------------- 8: bank 2 erased
u = Unit(False)
e, uc, s = u.e, u.uc, u.s
s.settle(3)
u.load(XML, 60)
ran = [0]
uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: ran.__setitem__(0, ran[0] + 1), begin=LO, end=HI)
ok = True
for name, ref, scr in PAGES:
    if name in ("Main, CTRL slots", "Reverb", "Sequence", "Mixer"):
        u.screen(ref, scr)
        u.paused = True
        u.poison(0x276BC201)
        ok = ok and s.gui_frame() and u.draw(0, 1)[0] and u.draw(1, 0)[0]
        u.paused = False
check("bank 2 erased: the pages draw over the same garbage, no instruction of ccvis.c runs", ok and not ran[0] and not s.b.crashes,
      (ran[0], s.b.crashes[-1:]))

print(f"{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED: ' + '; '.join(FAILS)}  ({time.time() - T0:.0f} s)")
sys.exit(bool(FAILS))
