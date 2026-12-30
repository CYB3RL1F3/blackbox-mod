"""The .seq tests' shared rig (test_seqfile*.py): the whole firmware (fwrig.Sim) with a project of 16 sample pads and
sequences written here, at a real tempo; a .seq saved and loaded as the unit does it (sl_save / sl_load on the GUI task,
the disk task's command, sf_frame and sf_tick once a GUI frame, the exchange in the audio task). Only the screens' part
(slu_frame) is left out: the results are taken here. Every note the engine starts or ends is recorded with its sample."""
import os
import pickle
import re
import struct
import sys
import time

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R9, UC_ARM_REG_R11, UC_ARM_REG_SP

sys.path.insert(0, os.getcwd())
import fwrig  # noqa: E402

T0, FAILS = time.time(), []
APP, DISK, ENGINE, SCR = fwrig.APP, fwrig.DISK_OBJ, fwrig.ENGINE, 0x73000000
LIVE, UNDO = APP + 0x1840, APP + 0xE868
OK, WAIT, BUSY, ROOM, CARD, FULL, BAD, WAV, ZONES = range(9)
STAT = "OK WAIT BUSY ROOM CARD FULL BAD WAV ZONES".split()
TRANSPORT_STOP, DMA2D = 0x08069A94, 0x52001000
ON, OFF, REL, TURN = 0x0805CEF4, 0x0805D070, 0x0805D56C, 0x0805DFC4


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok or got is None else f"   got {got}"), flush=True)
    if not ok:
        FAILS.append(name)


def end():
    print(f"-- {time.time() - T0:.0f} s")
    print("%d FAIL" % len(FAILS) if FAILS else "all pass")
    sys.exit(bool(FAILS))


def forked(fn, *a, **k):
    """fn in a child of this process, from the state here -> what it returned"""
    sys.stdout.flush()
    r, w = os.pipe()
    p = os.fork()
    if not p:
        os.close(r)
        try:
            d = fn(*a, **k)
        except BaseException as x:   # noqa: BLE001
            import traceback
            d = ("DIED", repr(x), traceback.format_exc())
        with os.fdopen(w, "wb") as f:
            f.write(pickle.dumps(d))
        sys.stdout.flush()
        os._exit(0)
    os.close(w)
    with os.fdopen(r, "rb") as f:
        d = f.read()
    os.waitpid(p, 0)
    d = pickle.loads(d)
    assert not (isinstance(d, tuple) and d and d[0] == "DIED"), d[2]
    return d


# ---- project text
PARAMS = dict(notesteplen=10, notestepcount=16, dutycyc=1000, quantsizeseq=1, dispmode=0, seqpadmapdest=0, seqplayenable=0,
              activeseqlayer=0, midioutchan=0, seqstepmode=1, midiseqcellchan=0)


def note(step, pitch=0, chan=0, ln=1, vel=100, cond=0, v2=0, off=0):
    """a <seqevent>. chan 0x100 | pad: a PADS tap; cond: the condition's index; v2: 4 a step = ratchets (value2)"""
    return (f'step="{step}" ' + (f'chan="{chan}" ' if chan else "") + f'type="note" strtks="{step * 960 + off}" pitch="{pitch}" '
            f'lencount="{ln}" lentks="{ln * 960}" velocity="{vel}"' + (f' cond="{cond}"' if cond else "")
            + (f' value2="{v2}"' if v2 else ""))


def lay(params=None, events=(), name=None, mods=()):
    return dict(PARAMS, **(params or {})), list(events), name, list(mods)


def cc(dest, num, chan=0, slot=0, amount=1000):
    return dict(dest=dest, src="midicc", slot=slot, amount=amount, mchan=chan, ccnum=num)


def cell_text(r, c, l, layer):
    p, ev, name, mods = layer
    s = f'<cell row="{r}" column="{c}" layer="1" seqsublayer="{l}" ' + (f'name="{name}" ' if name else "") + 'type="noteseq">\n'
    s += "            <params " + " ".join(f'{k}="{v}"' for k, v in p.items()) + "/>\n"
    for m in mods:
        s += "            <modsource " + " ".join(f'{k}="{v}"' for k, v in m.items()) + "/>\n"
    if ev:
        s += "            <sequence>\n" + "".join(f"                <seqevent {e}/>\n" for e in ev) + "            </sequence>\n"
    else:
        s += "            <sequence/>\n"
    return s + "        </cell>"


HEAD = '\ufeff<?xml version="1.0" encoding="UTF-8"?>\n<document>\n    <session version="2">\n'


def doc(layers, r=0, c=0):
    """a .seq as an older or another build might have written it (no value left out that a project has)"""
    while len(layers) < 4:
        layers = layers + [lay(dict((k, layers[0][0][k]) for k in ("dispmode",)))]
    return (HEAD + "".join("        " + cell_text(r, c, l, x) + "\n" for l, x in enumerate(layers))
            + "    </session>\n</document>\n").encode()


def project(base, seqs, tempo, mute=()):
    """the boot's own project with 16 samples, these sequences {(row, col): layers} and this tempo"""
    x = base.decode("utf-8")
    for k in range(16):
        m = re.search(rf'<cell row="{k // 4}" column="{k % 4}" layer="0" filename="" type="samtempl">', x)
        x = x.replace(m.group(0), f'<cell row="{k // 4}" column="{k % 4}" layer="0" filename="\\Kit\\h{k}.wav" type="sample">')
    x, n = re.subn(r'globtempo="\d+"', f'globtempo="{tempo}"', x)
    assert n == 1
    for (r, c), layers in seqs.items():
        for l in range(4):
            layer = layers[l] if l < len(layers) else lay(dict(dispmode=layers[0][0]["dispmode"]))
            x, n = re.subn(rf'<cell row="{r}" column="{c}" layer="1" seqsublayer="{l}"[^>]*type="noteseq">.*?</cell>',
                           lambda _: cell_text(r, c, l, layer), x, count=1, flags=re.S)
            assert n == 1, (r, c, l)
    return x.encode()


FILES = {f"h{k}.wav": fwrig.wav16(6000, seed=10 + k) for k in range(16)}
_md, _nc = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}


class Unit:
    def __init__(self, b2live=True, image=None):
        self.s = s = fwrig.Sim(image or fwrig.IMAGE, b2live, dict(FILES))
        assert s.ok, s.b.crashes
        self.e, self.uc, self.S = s.e, s.uc, s.e.sym
        self.uc.mem_map(SCR, 0x10000)
        s.settle(5)
        self.base = s.save_project()[2]
        self.live = b2live and "sf_tick" in self.S
        if "slu_frame" in self.S:
            self.e.stub(self.S["slu_frame"] & ~1)
        self.uc.ctl_flush_tb()
        self.log, self.hooked = [], False

    # ---- calls. GUI task code may wait for the audio task: a block then runs
    def r32(self, a):
        return self.e.r32(a) & 0xFFFFFFFF

    def r8(self, a):
        return self.e.r8(a)

    def r64(self, a):
        return struct.unpack("<q", self.uc.mem_read(a, 8))[0]

    def gui(self, fn, *args):
        """a call as the GUI task, the audio task's blocks between its waits as on the unit -> r0 (signed)"""
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC
        s, uc = self.s, self.uc
        fn = self.S[fn] & ~1 if isinstance(fn, str) else fn
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        sp = (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7
        for i, v in enumerate(args[4:]):
            uc.mem_write(sp + 4 * i, struct.pack("<I", v & 0xFFFFFFFF))
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, fwrig.RET | 1)
        pc, skip = fn, False
        for _ in range(400):
            s.running, s.yielded, s.skip_yield = "gui", False, skip
            uc.emu_start(pc | 1, fwrig.RET, count=400_000_000)
            s.running = None
            pc = uc.reg_read(UC_ARM_REG_PC)
            if not s.yielded:
                break
            ctx = uc.context_save()
            assert s.audio_block(), s.b.crashes
            uc.context_restore(ctx)
            skip = True
        assert pc == fwrig.RET, (hex(fn), hex(pc), s.b.crashes)
        r = uc.reg_read(UC_ARM_REG_R0)
        uc.context_restore(saved)
        return r - (1 << 32) if r >> 31 else r

    def param(self, rc, pid, v, pat=0):
        """a setting to the engine, as the app sends it"""
        self.gui(0x0804C59C, ENGINE, 0x10000 | rc[0] << 8 | rc[1], pid, v, 0, pat)

    # ---- time. A GUI frame every `gui` audio blocks (the unit: 60 frames, 375 blocks a second), a disk pass every block
    def step(self, n=1, gui=4):
        s = self.s
        for _ in range(n):
            assert s.audio_block(), s.b.crashes
            assert s.disk_step(), s.b.crashes
            if gui and s.blocks % gui == 0:
                assert s.gui_frame(), s.b.crashes

    def load(self, xml):
        s, e = self.s, self.e
        e.stubs.pop(TRANSPORT_STOP, None)
        self.uc.ctl_flush_tb()
        assert s.request_load(xml)[0]
        self.step(80, 1)
        self.step(330, 8)                                 # (the rig's faked card change stops everything once, late)
        e.stub(TRANSPORT_STOP)
        self.uc.ctl_flush_tb()
        self.eng = self.r32(ENGINE + 0x9A74)
        self.seq, o = {}, self.r32(self.eng + 0xFC08)
        while o:
            i = self.r32(o + 0x18)
            if i & ~0x303 == 0x10000:
                self.seq[(i >> 8 & 3, i & 3)] = o
            o = self.r32(o + 0x10)
        assert len(self.seq) == 16
        self.name = {a: k for k, a in self.seq.items()}
        if not self.hooked:
            self.hooked = True
            for a, f in ((ON, self._on), (OFF, self._off), (REL, self._rel), (TURN, self._turn)):
                self.uc.hook_add(UC_HOOK_CODE, f, begin=a, end=a)
            self.uc.ctl_flush_tb()
        self.log.clear()

    def now(self):
        """the clock: the sample the next block starts at"""
        return self.r64(self.eng)

    def _at(self, r):
        a = self.uc.reg_read(r)
        return self.now() + (a - (1 << 32) if a >> 31 else a)

    def _on(self, uc, a, sz, d):                          # (sequence, pitch, velocity, sample, channel | 0x100 pad, e)
        chan = struct.unpack("<I", uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 4))[0]
        self.log.append(("on", self._at(UC_ARM_REG_R3), self.name.get(uc.reg_read(UC_ARM_REG_R0)), uc.reg_read(UC_ARM_REG_R1),
                         uc.reg_read(UC_ARM_REG_R2), chan))

    def _off(self, uc, a, sz, d):                         # (sequence, pitch, sample, channel)
        self.log.append(("off", self._at(UC_ARM_REG_R2), self.name.get(uc.reg_read(UC_ARM_REG_R0)), uc.reg_read(UC_ARM_REG_R1),
                         uc.reg_read(UC_ARM_REG_R3)))

    def _rel(self, uc, a, sz, d):
        q = uc.reg_read(UC_ARM_REG_R0)
        self.log.append(("rel", self._at(UC_ARM_REG_R1), self.name.get(q), self.r32(q + 0x270)))

    def _turn(self, uc, a, sz, d):
        q = uc.reg_read(UC_ARM_REG_R11)
        self.log.append(("turn", self._at(UC_ARM_REG_R9), self.name.get(q)))

    def play(self, cells, on=True):
        """the transport from its start (no count-in) with these sequences switched on, as PLAY does; on=False: STOP"""
        e = self.e
        e.stubs.pop(TRANSPORT_STOP, None)
        self.uc.ctl_flush_tb()
        if on:
            for rc in cells:
                self.gui(0x08093ECC, self.store(rc), 0xBE, 1)
                self.param(rc, 0xBE, 1)
            self.uc.mem_write(self.eng + 0x128D4, b"\0")
        assert self.s.call(0x08051EB8 if on else 0x08052010, self.eng, on="audio")[0]
        self.step(1)
        assert self.r8(self.eng + 0x38) == int(on)
        e.stub(TRANSPORT_STOP)
        self.uc.ctl_flush_tb()

    # ---- the app's side and the engine's
    def store(self, rc, layer=0):
        return LIVE + 0x3C0 + rc[0] * 0x370 + rc[1] * 0xB0 + layer * 0x2C

    def notes(self, lst, ids=False):
        pool = self.r32(self.r32(lst + 16))
        h, n = self.r32(lst), self.r32(lst + 4)
        out = []
        for k in range(n):
            b = bytes(self.uc.mem_read(pool + 0x18 * (self.e.r16(h + 2 * k) & 0x3FFF), 0x18))
            out.append(b if ids else b[:12] + b[16:])
        return out

    def dump(self, st, ids=False):
        """4 pattern stores: settings (without "plays"), notes, CC records"""
        out = []
        for l in range(4):
            a = st + 0x2C * l
            en = self.r32(a + 4)
            ent = {self.e.r16(en + 8 * i): self.r32(en + 8 * i + 4) for i in range(self.e.r16(a + 0xA))}
            ent.pop(0xBE, None)
            m = self.r32(a + 0x10)
            mods = [bytes(self.uc.mem_read(m + 12 * i, 10)) for i in range(self.e.r16(a + 0x14))] if m else []
            out.append((ent, self.notes(a + 0x18, ids), mods))
        return out

    def cell(self, rc, ids=False):
        return self.dump(self.store(rc), ids)

    def engine(self, rc, ids=False):
        """what the engine plays: the 4 patterns (+ what the spare ones hold) and the sequence's settings"""
        q, out = self.seq[rc], []
        for k in range(8):
            p = q + 0x320 + 0x48 * k
            out.append((self.r32(p), self.r32(p + 4), self.r32(p + 8), self.e.r16(p + 0x40), self.notes(p + 0xC, ids) if self.r32(p + 0xC) else []))
        g = {o: self.r8(q + o) for o in (0x44, 0x50, 0x59, 0x5E, 0x5F, 0x69, 0xCA9)}
        g.update(pad=self.r32(q + 0xCAC), quant=self.r64(q + 0xCB0), pat=(self.r32(q + 0xC20) - q - 0x320) / 0x48, next=self.r32(q + 0xC24))
        return out, g

    def section(self):
        """how long the song's first section is in the engine: (step length, steps), the longest pattern it calls"""
        o = self.r32(self.eng + 0xFC08)
        while self.r32(o + 0x18) != 0x20303:
            o = self.r32(o + 0x10)
        return self.r32(o + 0x320), self.r32(o + 0x324)

    # ---- the feature
    def text(self, at, t):
        self.uc.mem_write(SCR + at, t.encode("latin1") + b"\0")
        return SCR + at

    def result(self):
        if not self.gui("sl_result", SCR + 0xE00):
            return None
        b = bytes(self.uc.mem_read(SCR + 0xE00, 0x108))
        return dict(kind=b[0], op=b[1], status=b[2], id=struct.unpack_from("<H", b, 4)[0], name=b[8:].split(b"\0")[0].decode())

    def seq_load(self, rc, data, name="x.seq"):
        """the file on the card and LOAD pressed -> what sl_load said"""
        if data is not None:
            self.s.card.files[name.lower()] = data
        return self.gui("sl_load", 1, 0x100 | rc[0] << 4 | rc[1], self.text(0x900, "0:\\Sequences\\" + name))

    def seq_save(self, rc, stem="s"):
        r = self.gui("sl_save", 1, 0x100 | rc[0] << 4 | rc[1], self.text(0x900, "0:\\Sequences"), self.text(0xA00, stem), 1)   # SL_KEEP
        if r != WAIT:
            return r, None
        r = self.finish()
        return r["status"], self.s.card.written.pop(("0:\\Sequences\\" + r["name"]).encode(), None)

    def finish(self, limit=1500, each=None):
        """steps until the request ends -> its result"""
        for i in range(limit):
            r = self.result()
            if r:
                return r
            self.step()
            if each:
                each(i)
        raise AssertionError("no result")

    def waiting(self, rc):
        return self.gui("sf_waiting", 0x100 | rc[0] << 4 | rc[1])

    # ---- the screen: the piano roll of a sequence, and what the whole display holds
    def screens(self):
        """a surface of its own and the DMA2D's fills done in it"""
        uc = self.uc
        self.guiobj = self.r32(0x24002E6C)
        uc.mem_map(0x74000000, 0x20000)
        if not any(a <= DMA2D <= z for a, z, _ in uc.mem_regions()):
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)

        def write(uc_, acc, addr, size, value, _):
            if addr != DMA2D or not value & 1:
                return
            q = lambda o: struct.unpack("<I", uc_.mem_read(DMA2D + o, 4))[0]  # noqa: E731
            if (value >> 16) & 7 == 3:
                nlr, omar, oor, opf, col = q(0x44), q(0x3C), q(0x40) & 0xFFFF, q(0x34) & 7, q(0x38)
                w, n, bpp = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF, {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(opf, 1)
                for y in range(n):
                    uc_.mem_write(omar + y * (w + oor) * bpp, col.to_bytes(4, "little")[:bpp] * w)
            uc_.mem_write(DMA2D + 4, struct.pack("<I", 2))

        def busy(uc_, acc, addr, size, value, _):
            cr = struct.unpack("<I", uc_.mem_read(DMA2D, 4))[0]
            uc_.mem_write(DMA2D, struct.pack("<I", cr & ~1))
        uc.hook_add(UC_HOOK_MEM_WRITE, write, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, busy, begin=DMA2D, end=DMA2D + 3)
        uc.ctl_flush_tb()

    def show(self, screen, rc=None):
        """a screen shown (0x12 the piano roll, of sequence rc)"""
        if rc:
            for at in (0x10, 0x18):
                self.uc.mem_write(APP + at, struct.pack("<IH", 0x080EAF38, 0x100 | rc[0] << 4 | rc[1]))
        self.gui(0x0809EAEC, APP, screen, 0, 0)
        self.step(4, 1)

    def frame(self):
        """every pixel of the display, drawn anew"""
        uc = self.uc
        uc.mem_write(0x74000000, struct.pack("<IHHBBH", 0x74001000, 320, 240, 5, 1, 1))
        uc.mem_write(0x74001000, bytes(320 * 240))
        uc.mem_write(0x74000100, struct.pack("<BBHII", 1, 0, 0, 0x74000000, 0))
        self.gui(0x080AB5B8, self.guiobj + 0x280, 0x74000100)
        return bytes(uc.mem_read(0x74001000, 320 * 240))

    def grid_button(self, rc, text):
        """one of the Sequence Grid's buttons (UNDO, CLR ...), found by its text, pressed and let go by stock's own touch handlers
        with sequence rc chosen. The lower-right knob goes to the first page that has it and back: CLR is on the clipboard's page
        (2.11), without bank 2 on stock's first (seqclip_b2.c)"""
        self.guiobj = self.r32(0x24002E6C)
        if self.r8(APP + 0x8CA4) != 0x2C:
            self.show(0x2C)
        self.uc.mem_write(SCR + 0x6C0, struct.pack("<HHIHHIII", 0xFC, 0, 0x080CFBA4, 0x100 | rc[0] << 4 | rc[1], 0, 0, 0, 0))
        self.gui(0x080A1718, APP, SCR + 0x6C0)
        self.step(4, 1)
        view = self.guiobj + GRID_VIEW
        assert self.r32(view) == 0x080F0E90 and self.e.r16(view + 0x1A90) & 0xFF == rc[0] << 4 | rc[1], hex(self.e.r16(view + 0x1A90))
        self.uc.mem_write(SCR + 0x6E0, bytes(0x40))

        def turn(to):
            """the knob to position `to`, from the one it is at (its stepper: 400 a position)"""
            d = to * 400 + 200 - self.r32(view + 0x1AE0)
            self.uc.mem_write(SCR + 0x6C0, struct.pack("<HHIHHiii", 0x32, 0, 0x080CFBA4, 0, 0, 3, d, 0))
            self.gui(self.r32(self.r32(view) + 0x34), view, SCR + 0x6C0)
        for page in (0, 2):
            if self.r32(view + 0x1AEC) != page:
                turn(page)
            assert self.r32(view + 0x1AEC) == page, (text, page, self.r32(view + 0x1AEC))
            at = [o for o in (0x214, 0xD4, 0x174, 0x34) if self.e.cstr(view + 0x3D5C + o + 0x65) == text]
            if at:
                break
        for fn in (0x080A3834, 0x080A3898):
            self.gui(fn, view + 0x3D5C + at[0], SCR + 0x6E0, 0)
        if page:
            turn(0)

    def state(self):
        """struct sf's first byte (0 = nothing under way)"""
        st = self.r32(self.s.call(self.S["j3_block_b2"], on="gui")[1] + J3_SL)
        return self.r8(st + 0x900) if st else 0


def diff(a, b):
    """what differs between two dumps, short"""
    if isinstance(a, dict) and isinstance(b, dict):
        return {k: (a.get(k), b.get(k)) for k in {**a, **b} if a.get(k) != b.get(k)}
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return [len(a), len(b)] + [(i, diff(p, q) if len(a) < 40 else (p, q)) for i, (p, q) in enumerate(zip(a, b)) if p != q][:4]
    return a, b


def cexpr(n):
    h = open("src/j3.h").read()
    b = re.search(rf"#define {n}\s+(.*?)(/\*.*)?$", h, re.M).group(1)
    b = re.sub(r"(0x[0-9a-fA-F]+|\d+)u\b", r"\1", b)
    return eval(re.sub(r"\bJ3_\w+", lambda m: str(cexpr(m.group(0))), b))


GRID_VIEW = 0x39F90                                       # seqclip_b2.c G_VIEW
J3_SL = cexpr("J3_SL") if "J3_SL " in open("src/j3.h").read() else 0


def rel(log, rc, t0, t1=None):
    """the notes of a sequence from sample t0 (to t1), their samples counted from t0; without the ends of older notes"""
    on, out = set(), []
    for l in sorted((l for l in log if l[2] == rc and l[0] in ("on", "off") and l[1] >= t0 and (t1 is None or l[1] < t1)), key=lambda l: l[1]):
        if l[0] == "on":
            on.add((l[3], l[5]))
        elif (l[3], l[4]) not in on:
            continue
        out.append((l[0], l[1] - t0) + l[3:])
    return out


def alike(a, b, slack=0):
    """two lists of rel(): the same notes at the same samples; an end may be `slack` samples off (stock looks for ends once
    a block: with another place of the loop's start in its block they move)"""
    key = lambda x: (x[2:], x[0], x[1])  # noqa: E731
    a, b = sorted(a, key=key), sorted(b, key=key)
    return len(a) == len(b) and all(x[0] == y[0] and x[2:] == y[2:] and abs(x[1] - y[1]) <= (slack if x[0] == "off" else 0)
                                    for x, y in zip(a, b))


# ---- the sequences the tests load
K = lambda n=0, **k: dict(k, dispmode=n)  # noqa: E731
AB = lambda a, b: 100 + b * (b - 1) // 2 - 1 + a - 1  # noqa: E731    PLAY = A:B (cond.c)
SEQS = {
    "pads": [lay({"seqpadmapdest": 3, "color": 5, "name1": 0x20746148, "name2": 0x63697254, "name3": 0x6B}, [note(i, chan=0x108 + i % 8, ln=1 + (i == 4), v2=(0, 4, 0, 8, 2)[i % 5],
                                       cond=(AB(1, 2) if i == 6 else AB(2, 2) if i == 7 else 0)) for i in range(16)]),
             lay({}, [note(2, chan=0x109)]), lay(), lay({"notestepcount": 32}, [note(20, chan=0x10F)])],
    "keys": [lay(K(1, seqpadmapdest=6), [note(i, pitch=48 + i, ln=4 if i % 4 == 0 else 1, vel=40 + i, v2=8 if i == 3 else 0)
                                         for i in range(16)]), lay(K(1)), lay(K(1), [note(2, pitch=50)]), lay(K(1))],
    "midi": [lay(K(2, midioutchan=3, midiseqcellchan=6), [note(i, pitch=60 + i, ln=2) for i in range(0, 16, 2)])],
    "mout": [lay({"midioutchan": 5, "quantsizeseq": 4, "seqstepmode": 0}, [note(i, chan=0x108 + i % 4, off=i % 3 * 100) for i in range(16)])],
    "mod": [lay(K(3), [note(i, pitch=i * 8) for i in range(16)])],
    "euclid": [lay({"notestepcount": 64, "euclid": 1}, [note(i, chan=0x100 + i % 5) for i in range(0, 64, 3)])],
    "layer2": [lay({"activeseqlayer": 2}, [note(0, chan=0x108)]), lay({"activeseqlayer": 2}),
               lay({"activeseqlayer": 2, "notestepcount": 8}, [note(i, chan=0x109) for i in range(0, 8, 3)]), lay({"activeseqlayer": 2})],
    "one": [lay({"notestepcount": 1}, [note(0, chan=0x10A)])],
    "short": [lay({"notestepcount": 6, "notesteplen": 12, "quantsizeseq": 9}, [note(i, chan=0x108 + i) for i in range(6)])],
    "empty": [lay()],
}
# (the last step's ratchet goes on past the loop's end: its hits still to come end with the old one)
OLD = [lay({"notestepcount": 4, "quantsizeseq": 4}, [note(0, chan=0x100), note(1, chan=0x101, v2=4), note(3, chan=0x102, ln=3, v2=4), note(2, chan=0x103, ln=2, v2=8)]),
       lay({"notestepcount": 4}, [note(0, chan=0x101)])]
OTHER = [lay({}, [note(i, chan=0x104 + i % 4, v2=(0, 4)[i % 2]) for i in range(16)])]


class Count:
    """instructions run, by the rig's stage ("gui", "disk", "audio", "call") -> n; within: only inside these functions"""

    def __init__(self, u):
        self.u, self.n, self.h = u, {}, None

    def __enter__(self):
        self.h = self.u.uc.hook_add(UC_HOOK_BLOCK, self._b)
        self.u.uc.ctl_flush_tb()
        return self

    def __exit__(self, *a):
        self.u.uc.hook_del(self.h)
        self.u.uc.ctl_flush_tb()

    def _b(self, uc, a, sz, _):
        k = _nc.get((a, sz))
        if k is None:
            k = _nc[(a, sz)] = sum(1 for _ in _md.disasm_lite(bytes(uc.mem_read(a, sz)), a)) or 1
        st = self.u.s.b.stage
        self.n[st] = self.n.get(st, 0) + k

    def take(self):
        n, self.n = self.n, {}
        return n
