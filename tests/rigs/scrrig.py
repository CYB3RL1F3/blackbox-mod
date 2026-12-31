"""The rig of SCRIPT's engine (test_script_engine.py, test_script_audio.py; scr_eng.c, scr_sound.c, scr_curve.c):
macrig.py's Mac (the whole firmware, noise at power-on) with scripts that the unit's own reader has read, handed over as
scr_load.c does it (scr.h, the hand-over) but without scr_load.c: what it does by itself is left out, and what the
engine tells it is written down."""
import os

from macrig import *  # noqa: F401,F403
from macrig import Mac, struct
from padfxrig import SCRATCH, UC_HOOK_BLOCK
from page2rig import cvalue
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP

SOURCE = 0x1100                                             # scr.h SCR_SRC
ALL = 16                                                    # scr.h SCR_ALL
PLACES = 17
PF_SCR = 0x80
CALL_STEPS, BLOCK_STEPS = 4000, 8000
LIGHT_STEPS = 40
PERMANENT_ALLOC = 0x0804436C
TRANSPORT_STOP = 0x08069A94
SET_TEMPO = 0x08069BEC
CARD = SCRATCH + 0xF00                                      # sc_card's functions, in memory that is not the unit's
CARD_TABLE, PATH, ERROR, TEXT = (SCRATCH + k for k in (0xC00, 0xC40, 0xD00, 0xD80))
READER_ROOM = 0x40000
ENGINE_SAMPLE, ENGINE_BASE_TICK, ENGINE_BASE_SAMPLE = 0, 8, 0x10
ENGINE_BPM, ENGINE_TICK, ENGINE_PLAYING = 0x18, 0x30, 0x38
NAMES = ("J3_SCR", "SCR_ENG_BYTES", "SCR_CURVE_BYTES", "sizeof(struct scr_ready)", "offsetof(struct sc_prog, inst)",
         "offsetof(struct sc_prog, uses)", "offsetof(struct sc_prog, most)", "offsetof(struct sc_inst, used)",
         "SC_E_NOFILE", "SC_E_LONG", "SC_E_RESULT", "SC_U_LIVE")
HAS_SCRIPT = os.path.exists("src/scripts/scr.h")
C = {k: cvalue(k, "scr.h") for k in NAMES} if HAS_SCRIPT else {}


class Scr(Mac):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.has = "scr_tick" in self.sym
        self.kept, self.stopped, self.programs, self.places = [], [], {}, {}
        if self.has:
            self._without_loader()
            self.block = self.room(C["SCR_ENG_BYTES"] + C["sizeof(struct scr_ready)"], clear=True)
            self.ready = self.block + C["SCR_ENG_BYTES"]
            self.w32(self.j3() + C["J3_SCR"], self.block)

    def _without_loader(self):
        def stopped():
            n = self.e.arg(0)
            self.stopped.append((n, self.e.arg(2)))
            self.end(n)
        self.e.stub(self.sym["scr_slots"] & ~1)             # (every GUI frame: these pads' slots are in no cell)
        self.e.stub(self.sym["scr_keep"] & ~1, lambda: self.kept.append(self.e.arg(0)))
        self.e.stub(self.sym["scr_stopped"] & ~1, stopped)
        for loaders_own in ("scr_disk", "scr_frame"):       # (scr_load.c's pass, scr_xml.c's messages)
            if loaders_own in self.sym:
                self.e.stub(self.sym[loaders_own] & ~1, value=0)
        for i, function in enumerate((self._open, self._read, self._work)):
            self.uc.mem_write(CARD + 4 * i, b"\x70\x47\x00\xbf")
            self.e.stub(CARD + 4 * i, function)
        self.uc.ctl_flush_tb()

    # ---- memory
    def room(self, n, clear=False):
        """from the permanent allocator, on a whole 8: noise, or cleared"""
        ok, at = self.s.call(PERMANENT_ALLOC | 1, n + 8, on="disk")
        assert ok, self.s.b.crashes
        at = (at + 7) & 0xFFFFFFF8
        self.uc.mem_write(at, (b"\0" if clear else b"\xA5") * n)
        return at

    def i64(self, a):
        return struct.unpack("<q", self.uc.mem_read(a, 8))[0]

    # ---- the card
    def _open(self):
        at, path = self.uc.reg_read(UC_ARM_REG_R1), b""
        while (letter := bytes(self.uc.mem_read(at + len(path), 1))) != b"\0":
            path += letter
        text = self.files.get(path.decode().rsplit("\\", 1)[-1])
        self.left = (text or "").encode()
        self.uc.reg_write(UC_ARM_REG_R0, C["SC_E_NOFILE"] if text is None else 0)

    def _read(self):
        to, n = self.uc.reg_read(UC_ARM_REG_R1), self.uc.reg_read(UC_ARM_REG_R2)
        piece, self.left = self.left[:n], self.left[n:]
        self.uc.mem_write(to, piece)
        self.uc.reg_write(UC_ARM_REG_R0, len(piece))

    def _work(self):
        self.uc.reg_write(UC_ARM_REG_R0, 0)

    def disk(self, name, *a):
        """a call in the disk task, its fifth argument on the stack -> its answer, signed"""
        if len(a) > 4:
            self.w32(self.s.disk_sp - 0x800, a[4])
        ok, r = self.s.call(self.sym[name] | 1, *a[:4], on="disk")
        assert ok, self.s.b.crashes
        return r - (r >> 31 << 32)

    # ---- a script, as scr_load.c has it
    def read(self, files):
        """a text, or {name: text} with the script first -> its program's address"""
        self.files = files if isinstance(files, dict) else {"s.ts": files}
        if not hasattr(self, "reader"):
            self.reader = self.room(READER_ROOM)
            self.uc.mem_write(CARD_TABLE, struct.pack("<4I", 0, CARD | 1, CARD + 4 | 1, CARD + 8 | 1))
        self.uc.mem_write(PATH, b"\\Scripts\\" + next(iter(self.files)).encode() + b"\0")
        if self.disk("sc_compile", self.reader, READER_ROOM, PATH, CARD_TABLE, ERROR):
            self.disk("sc_error_text", ERROR, TEXT)
            raise AssertionError(bytes(self.uc.mem_read(TEXT, 53)).split(b"\0")[0])
        n = self.r32(self.reader + 4)
        p = self.room(n)
        self.uc.mem_write(p, bytes(self.uc.mem_read(self.reader, n)))
        return p

    def instance_at(self, n, place):
        return self.ready + 4 * 16 + 4 * (n * PLACES + place)

    def instances(self, n):
        """makes those that script n takes now and are not there yet -> scr_insts' answer"""
        p = self.programs[n]
        wanted = self.disk("scr_insts", n, p)
        for place in range(PLACES):
            if wanted >> place & 1 and not self.r32(self.instance_at(n, place)):
                at = self.room(self.r32(p + C["offsetof(struct sc_prog, inst)"]))
                assert self.disk("sc_init", p, at, 1 + n * PLACES + place, 1000000, 0) == 0
                self.w32(self.instance_at(n, place), at)
        return wanted

    def uses(self, n):
        return self.r16(self.programs[n] + C["offsetof(struct sc_prog, uses)"])

    def steps_of(self, n, place=ALL):
        """the steps that the last call of this instance took"""
        return self.r32(self.r32(self.instance_at(n, place)) + C["offsetof(struct sc_inst, used)"])

    def is_curved(self, n):
        most = self.r16(self.programs[n] + C["offsetof(struct sc_prog, most)"])
        return not self.uses(n) & C["SC_U_LIVE"] and not 0 < most <= LIGHT_STEPS

    def begin(self, n, files, places=(ALL,)):
        """script n is ready, with a slot on it at each of `places` (a pad, ALL: an FX, a macro)"""
        self.end(n)
        p = self.programs[n] = self.read(files)
        for place in places:
            self.follow(n, place)
        self.instances(n)
        room = self.room(C["SCR_CURVE_BYTES"]) if self.is_curved(n) else 0
        self.disk("scr_begins", n, p, room)
        self.w32(self.ready + 4 * n, p)

    def end(self, n):
        self.w32(self.ready + 4 * n, 0)
        self.uc.mem_write(self.instance_at(n, 0), bytes(4 * PLACES))

    def follow(self, n, place):
        """a slot of `place` on script n -> where it reads"""
        ok, at = self.s.call(self.sym["scr_value"] | 1, SOURCE + n, place)
        assert ok, self.s.b.crashes
        self.places[n, place] = at
        return at

    def look_at_slots(self):
        """the GUI's look at the project's slots, once a frame"""
        stub = self.e.stubs.pop(self.sym["scr_slots"] & ~1)
        self.uc.ctl_flush_tb()
        self.disk("scr_slots")
        self.e.stubs[self.sym["scr_slots"] & ~1] = stub
        self.uc.ctl_flush_tb()

    def value(self, n, place=ALL):
        return self.rf(self.places[n, place])

    def ahead(self, passes=1):
        """passes of the disk task, for the curves"""
        for _ in range(passes):
            self.disk("scr_ahead")

    def engine_word(self, field):
        """one of the engine's own words (scr_eng.h), its address"""
        return self.block + cvalue(f"offsetof(struct script_engine, {field})", "scr_eng.h")

    # ---- the transport and the clock
    def stop(self):
        self.e.stubs.pop(TRANSPORT_STOP, None)
        self.uc.ctl_flush_tb()
        assert self.s.call(TRANSPORT_STOP | 1, self.eng(), on="audio")[0]

    def keep_playing(self):
        """the transport's own stop held off: the project has no sequence"""
        self.e.stub(TRANSPORT_STOP)
        self.uc.ctl_flush_tb()

    def next_beats(self):
        """the place of the block to come, from the engine's own words"""
        g = self.eng()
        frames = self.i64(g + ENGINE_SAMPLE) + 128 - self.i64(g + ENGINE_BASE_SAMPLE)
        return (self.i64(g + ENGINE_BASE_TICK) + frames * self.rf(g + ENGINE_BPM) / 3000) / 960

    def tick(self):
        """the engine's own tick, of the block that has been"""
        return self.i64(self.eng() + ENGINE_TICK)

    # ---- what is called, what it costs
    def calls(self, name, what=lambda: 1):
        """-> a list that gets what() at each call of this function, from here on"""
        got, at = [], self.sym[name] & ~1
        self.uc.hook_add(UC_HOOK_CODE, lambda *a: got.append(what()), begin=at, end=at)
        self.uc.ctl_flush_tb()
        return got

    def count(self, *names):
        """from here on: self.n, of whole audio blocks; self.fn {name: [each call's, with all it calls]}"""
        size, self.n, self.fn, running = {}, 0, {k: [] for k in names}, []
        entries = {self.sym[k] & ~1: k for k in names if k in self.sym}

        def block(uc, a, sz, _):
            k = size.get((a, sz))
            if k is None:
                k = size[a, sz] = len(list(self.md.disasm_lite(bytes(uc.mem_read(a, sz)), a))) or 1
            if self.s.b.stage == "audio":
                self.n += k
            sp = uc.reg_read(UC_ARM_REG_SP)
            while running and [a, sp] == running[-1][1:3]:
                name, _, _, n = running.pop()
                self.fn[name].append(n)
                if running:
                    running[-1][3] += n
            if a in entries:
                running.append([entries[a], uc.reg_read(UC_ARM_REG_LR) & ~1, sp, 0])
            if running:
                running[-1][3] += k
        self.uc.hook_add(UC_HOOK_BLOCK, block)
        self.uc.ctl_flush_tb()
