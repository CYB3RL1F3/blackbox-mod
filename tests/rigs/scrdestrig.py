"""The rig of the settings that follow a script (test_script_dest*.py; src/seqs/seqsrc.c, fxsend.c, revmod.c, fx34.c):
scrrig.py's Scr with slots that say a script, in the project or put there while it plays, by the app's own doors, and a
MOD SEQ beside each script that has the same values, block for block."""
import struct
import sys

import numpy as np

import page2rig
from macrig import DELAY, EQ, FX3, FX4, REVERB, fxcell, hashlib, par, row  # noqa: F401
from padfxrig import APP, HEAD, PAD_N, SCRATCH, UC_HOOK_CODE  # noqa: F401
from scrrig import ALL, HAS_SCRIPT, SOURCE, Scr, check, done  # noqa: F401
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0

SLOT_PUT = 0x08094A98                                       # a cell's slot, by its record
NAME_TO_ID = 0x0808E368                                     # a slot's dest=".." -> the setting's number
REF_TAG = 0x080EAF38
SET_SLOT, BY_OUR_ROWS = 0x71, 0x1F2 << 16                   # the MOD page's message; seqpage.c P_MODSEQ
QUEUE_AT, QUEUE_N = 0x24000DE0, 0x604
FX_CELL, SEQUENCE = 16, 32                                  # Dest.record's cells after the pads: FX rows, sequence 1
EQ_LOOK = page2rig.cvalue("J3_PGM + 7u", "pgm.h")
FXS_SCAN = page2rig.cvalue("J3_FXS + 8u", "j3.h")           # fxsend.c struct fxs scan: the pad the next frame reads
MOD_SEQ = 0x4000
NO_FILE = 0x1110                                            # scr.h SCR_SRC_NONE: SCRIPT, no file chosen yet
NOTE = {"loopmode": 1, "loopmodes": 1, "samtrigtype": 1, "midimode": 1, "polymode": 2}
CLIP = {"beatcount": 0, "quantsize": 7, "synctype": 5, "stretch": 0, "interpqual": 0, "polymode": 0, "envattack": 0,
        "envrel": 0}
SLICER = {**CLIP, "synctype": 1, "slicersync": 0, "quantsize": 0, "playthru": 1}
# {kind: (mode, settings, WAV number, note; None: a finger on the pad)}
KINDS = {"Sample": (0, {}, 1, 60), "Multisample": (0, {"multisammode": 1}, 1, 60), "Granular": (3, {}, 1, 60),
         "Wavetable": (0, {"wtwave": 1}, None, 60), "Oscillator": (0, {"oscshape": 1}, None, 60),
         "Clip": (1, CLIP, 1, 60), "Slicer": (2, SLICER, 1, None)}
STEP = 0.007874015718698502                                 # one step of a MOD SEQ: seqsrc.c's 1.0f / 127.0f
STEPS = (0, 64, 127, 20, 90, 3, 110, 45, 127, 0, 72, 33, 100, 8, 56, 81)
# three scripts and, by the same tables, three MOD SEQs: (steps, blocks a step)
TABLES = ((STEPS, 8), (STEPS, 5), (STEPS, 13))
STEPPED = "let n = 0; const LIST = %s;\nexport default () => LIST[Math.floor(n++ / %d) %% %d] * " + repr(STEP)


class Dest(Scr):
    """slots on scripts: src="js0" .. "js15" in the project, SOURCE + n in put()"""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.uc.hook_add(UC_HOOK_CODE, self._name, begin=self.sym["sx_src_code_b2"] & ~1,
                         end=self.sym["sx_src_code_b2"] & ~1)
        self.tables, self.played = TABLES, None             # begin_stepped, count_blocks
        self.sequence = {}                                  # {number: its value now, 0 .. 127}; none: no such MOD SEQ
        self.e.stubs[self.sym["stepmod_value"] & ~1] = self._step
        self.uc.ctl_flush_tb()

    def _name(self, uc, *_):
        """the project's name for a script is another part's: "js<n>" stands for it here"""
        name = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R0), 5)).split(b"\0")[0]
        if name[:2] == b"js" and name[2:].isdigit():
            uc.reg_write(UC_ARM_REG_R0, SOURCE + int(name[2:]))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _step(self):
        self.e.ret(self.sequence.get(self.e.arg(0), 0xFFFFFFFF))

    # ---- a slot
    def source(self, name):
        """a source's code, by its name in a project"""
        return self.s.call(self.sym["sx_src_code_b2"] | 1, self.text(0x900, name))[1] & 0xFFFF

    def ident(self, name):
        return self.s.call(NAME_TO_ID | 1, self.text(0x900, name))[1]

    def key(self, pad, note, on=1):
        """a note on this pad, or a finger on it (None: a Slicer then plays the slice of its Slice knob)"""
        kind, velocity = (0x42, 100) if on else (0x43, 0)
        self.s.pad_msg(kind, pad >> 2, pad & 3, note or 0, velocity, keyed=int(note is not None))

    def record(self, cell):
        """a cell's own record in the app, and how the app's messages name it. cell: a pad, FX_CELL + an FX row, or
        SEQUENCE"""
        if cell == SEQUENCE:
            return APP + 0x1C00, 0x100
        if cell >= FX_CELL:
            return row(cell - FX_CELL), 0x300 + 16 * (cell - FX_CELL)
        return self.cell(cell), cell >> 2 << 4 | cell & 3

    def put(self, cell, name, code, amount=1000, slot=0, steps=0):
        """a slot as the MOD page sets it: the cell's own record, then the message that tells the engine"""
        target, at = self.ident(name), SCRATCH + 0xE40
        record, ref = self.record(cell)
        self.uc.mem_write(at, struct.pack("<iHHhH", amount, code, target, slot, 0))
        assert self.s.call(SLOT_PUT | 1, record, at)[0], self.s.b.crashes
        n = self.r32(QUEUE_AT + QUEUE_N)
        self.uc.mem_write(QUEUE_AT + (n & 63) * 24, struct.pack("<HHIHHIII", SET_SLOT, 0, 0x080CFBA4, ref, 0,
                                                                target << 16 | slot, BY_OUR_ROWS, 0))
        self.w32(QUEUE_AT + QUEUE_N, n + 1)
        if cell == FX_CELL + EQ:                            # a macro's: its page has the next frame look (maclist.c)
            self.uc.mem_write(self.j3() + EQ_LOOK, b"\1")
        elif cell < FX_CELL:                                # the pad on the MOD page is read in every frame: its sends
            self.uc.mem_write(self.j3() + FXS_SCAN, bytes([cell]))
            if self.pf() > 2:                               # .. and its settings of ours (padfx.c look: struct pf seen)
                self.w32(self.pf() + HEAD + 16 * PAD_N + 8 * cell, 0)
        self.steps(steps)

    def put_all(self, cell, settings, code, amounts=None):
        """a slot on each of these settings, once they are read. amounts: {setting: its Amount}, 700 for the others"""
        for setting in settings:
            self.put(cell, setting, code, (amounts or {}).get(setting, 700))
        self.steps(6)

    # ---- a project, its sound
    def one_pad(self, kind, more=None, slots=()):
        """a project with one pad of this kind, these slots on it, FX 3 behind its sends"""
        mode, settings, wav, _ = KINDS[kind]
        grains = {"graincount": 6, "grainsizeperc": 300, "graindensity": 600} if kind == "Granular" else {}
        stretch = {"stretch": 4} if kind == "Clip" else {}
        at = {**NOTE, "pfilter": 1, "pfcutoff": 700, "pdtype": 1, "pdtime": 3, "pdsend": 200, "fx3send": 300,
              **settings, **grains, **stretch, **(more or {})}
        return fxcell(self.project({0: (mode, at, slots, wav)}), FX3, {"fx34s1": 600, "fx3crush": 500})

    def sides(self):
        """the last block's samples, left and right (24 bits in 32)"""
        x = np.frombuffer(self.s.out(), "<i4")[:512].astype(np.int64)
        x = (x + (1 << 23)) % (1 << 24) - (1 << 23)
        return x[1::4], x[3::4]

    # ---- scripts and MOD SEQs with the same values
    def begin_stepped(self):
        """scripts 0 .. 2: the steps of self.tables"""
        for n, (steps, rate) in enumerate(self.tables):
            self.begin(n, STEPPED % (list(steps), rate, len(steps)))

    def same_steps(self):
        """MOD SEQs 1 .. 3 have, in the block to come, the values that scripts 0 .. 2 will have in it"""
        for n, (steps, rate) in enumerate(self.tables):
            step = self.played // rate
            self.sequence[n + 1] = steps[step % len(steps)] | (step + 1 & 0x7F) << 8

    def count_blocks(self, scripts=True):
        """From here on every block has its same_steps, and self.sounds its digest. self.played: the calls of the three
        scripts so far. scripts: they begin"""
        counted, self.played, self.sounds, block = self.played is not None, 0, [], self.s.audio_block
        if scripts:
            self.begin_stepped()
        if counted:
            return

        def audio(*a):
            self.same_steps()
            self.played += 1
            ok = block(*a)
            self.sounds.append(hashlib.sha256(self.s.out()).hexdigest()[:8])
            return ok
        self.s.audio_block = audio


class Glass(Dest):
    """... with the pictures: the screen as it is shown (page2rig.py's DMA2D and layers)"""
    _idle, _dma2d, _lcd, pic = (getattr(page2rig.Unit, k) for k in ("_idle", "_dma2d", "_lcd", "pic"))

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.lcd, self.shown = [bytes(page2rig.W * page2rig.H)] * 2, [0, 0]
        first, last = page2rig.DMA2D, page2rig.DMA2D + 0x3FF
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=first, end=last)
        self.uc.hook_add(UC_HOOK_MEM_READ, self._idle, begin=first, end=last)
        self.uc.hook_add(UC_HOOK_CODE, self._lcd, begin=0x0808F7E8, end=0x0808F7E8)
        self.uc.ctl_flush_tb()


# ---- a test's parts, by their names on its command line
SCENES = {}


def scene(function):
    """a part of a test: it gives [(what is checked, right, the details)]"""
    SCENES[function.__name__] = function
    return function


def unit():
    """the unit with SCRIPT; a firmware without it fails the test"""
    if not HAS_SCRIPT:
        check("the firmware has SCRIPT", False, "src/scripts/scr.h is not there")
        done()
    u = Dest()
    if not u.has:
        check("the firmware has SCRIPT's engine", False, "scr_tick is not there")
        done()
    return u


def run_scenes():
    for name in [k for k in SCENES if not sys.argv[1:] or k in sys.argv[1:]]:
        for result in SCENES[name]():
            check(*result)
    done()
