"""Where CYBERBOX's own settings go in the engine (chopmode.c chop_set, j3_xml.c j3_setting) under Unicorn.

The ids CYBERBOX gave its settings are registered by no one else, in stock or in the mod (test_param_ids.py), but some
are NOT free in the engine: its transport object (engine id 0x10400, handler 0x08068cf4, jump table 0x08068d6c) takes
0x181 (Color) as the song position, and acts on 0x185 / 0x187 (the name's first two words) too. The app posts a cell's
setting to the cell's own engine object - a pad 0xRRCC, a sequence 0x1RRCC, the global cell 0x40 / 0x140 0x400 /
0x10400 - through stock's set handler FUN_0809fa50 whatever the cell holds; pads and sequences are safe because the
transport reads only its own id off the queue it shares with sequence 0x10001 (0x08068d40). Stock's page builder
FUN_080996b0 gives the cell 0x140 the sequence tab's pages, Color among them (its 0x140 case is dead code), so the guard
is chop_set's: CYBERBOX's settings are given to a pad or a pattern layer (rows 0..3, layer 0 or 1) and nothing else.

Real firmware runs for all of it, from the PATCHED image: the cell types, the registry, the app's constructor
FUN_080973a8 and its cells FUN_0809a028, chop_set and stock's set handler behind it, the sequence's engine sync
FUN_080985a0, bank 2's name_set. Recorded (the push is answered as taken): every app -> engine ring push FUN_08051738
(cmd, object id, setting id, value) and every engine bus post FUN_080518dc. Stubbed: the GUI post FUN_080b5758, the RTOS
queue send FUN_08088402 and the disk object's copy of the global store FUN_08090cbc (the settings file's save, after a
global setting), the playback state FUN_08097860.
Checked, with bank 2 and with it erased:
  - every one of CYBERBOX's 16 settings set on pads (0x00, 0x12, 0x33, 0x34) and on sequences (0x100, 0x121, 0x134): each
    reaches the pad's (0xRRCC) / the sequence's (0x1RRCC) object, and no other
  - the same 16 on the global cell 0x40 / 0x140, row-4 cells, sections and FX: nothing posted at all; stock's set alone
    on (0x140, 0x181) does post (0x10400, 0x181, v): the guard is what stops it (GAP5-2's case)
  - Live Mode (0x1f0, a global setting) on the global cell still posts as stock does, to 0x400
  - Mode changes on a pad through every list position (Oscillator and Wavetable with bank 2), a sequence's engine sync
    (all four layers), names set (bank 2): no CYBERBOX setting to any object but the cell's own
  - over the whole run: no push of 0x181 / 0x185 / 0x187 / 0x18a / 0x18b / 0x192 / 0x193 / 0x163 / 0x165 / 0x13d..0x142 /
    0x164 / 0x1f0 to the transport (0x10400), and none of the 16 to 0x400 / 0x401
NOT run: the engine's side (what the transport does with a message: GAP5's research, emulated), a project load's sync on
the full boot (test_bootmem.py boots it), the GUI views that send these messages.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

from emu import ARGS, BASE, RET, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
img = open(IMG, "rb").read()
APP, TAG_REF, REF, TEXT = 0x24020088, 0x080EAF38, 0x24068000, 0x24068100
RING_PUSH, BUS_POST, SET_PARAM = 0x08051738, 0x080518DC, 0x0809FA50
J3 = (0x181, 0x185, 0x187, 0x18A, 0x18B, 0x192, 0x193, 0x163, 0x165, 0x13D, 0x13E, 0x13F, 0x140, 0x141, 0x142, 0x164)
TRANSPORT = 0x10400
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    fails += 0 if ok else 1


class App:
    def __init__(self, bank2=True):
        e = self.e = Emu(IMG, "out/cave.elf")
        for a, n in ((0x00000000, 0x10000), (0xC0000000, 0x4000000), (0x38800000, 0x1000), (0x58024000, 0x1000),
                     (0x20000000, 0x80000), (0x30000000, 0x48000), (0x38000000, 0x10000), (0x50003000, 0x1000)):
            e.uc.mem_map(a, n)
        e.uc.mem_write(0x24000000, img[0x080F1D80 - BASE:0x080F1E78 - BASE])   # stock's initialised data
        if not bank2:
            e.uc.mem_write(0x08100000, b"\xff" * 0xE0000)
        self.pushes, self.scene = [], "boot"

        def push():
            m = bytes(e.uc.mem_read(e.arg(1), 24))
            oid, pid, val = struct.unpack_from("<IIi", m, 8)
            self.pushes.append((self.scene, m[0], oid, pid & 0xFFFF, val))
            e.ret(1)

        def bus():
            m = bytes(e.uc.mem_read(e.arg(1), 24))
            oid, pid, val = struct.unpack_from("<IIi", m, 8)
            self.pushes.append((self.scene, -m[0], oid, pid & 0xFFFF, val))
            e.ret(0)

        def not_playing():
            e.uc.mem_write(e.arg(0), struct.pack("<iii", 0, 0, -100))
            e.ret(0)

        def oom():
            raise RuntimeError("out of permanent SDRAM: FUN_0804436c's hang")

        e.stubs[RING_PUSH] = push
        e.stubs[BUS_POST] = bus
        e.stub(0x080B5758)
        e.stub(0x08088402, value=0)
        e.stub(0x08090CBC)                                      # ... and the global store's copy for that save
        e.stubs[0x08097860] = not_playing
        e.stubs[0x0808A37C] = oom
        e.w32(0x24000088, 0xC4000000)
        e.w32(0x2400008C, 0xC0000000)
        e.w32(0x24002E7C, 0)
        self.call(0x08094C64)
        self.call(0x0808E4E8)
        e.uc.mem_write(0x24030000, bytes(0x100))
        self.call(0x0808C158, 0x24030000)
        self.call(0x080973A8, APP)
        self.call(0x0809A028, APP)
        e.meter_up()
        self.live = self.call(e.sym["b2_live"])

    def call(self, fn, *args, count=400_000_000):
        e = self.e
        for i, v in enumerate(args):
            e.uc.reg_write(ARGS[i], v & 0xFFFFFFFF)
        e.uc.reg_write(UC_ARM_REG_SP, STACK)
        e.uc.reg_write(UC_ARM_REG_LR, RET | 1)
        e.uc.emu_start((e.sym[fn] if isinstance(fn, str) else fn) | 1, RET, count=count)
        assert e.uc.reg_read(UC_ARM_REG_PC) == RET, f"{fn} did not return: pc {e.uc.reg_read(UC_ARM_REG_PC):#x}"
        return e.uc.reg_read(UC_ARM_REG_R0)

    def ref(self, cid, sub=0):
        self.e.uc.mem_write(REF, struct.pack("<IHH", TAG_REF, cid, sub))
        return REF

    def chop_set(self, cid, pid, v):
        self.e.w32(STACK, 0)                                   # the handler's 5th argument
        n = len(self.pushes)
        self.call("chop_set", APP, self.ref(cid), pid, v)
        return self.pushes[n:]


def obj_of(cid):
    """the engine object a cell's settings go to: a pad 0xRRCC, a sequence 0x1RRCC"""
    return (cid >> 8) << 16 | ((cid >> 4) & 0xF) << 8 | cid & 0xF


PADS, SEQS = (0x00, 0x12, 0x33, 0x34), (0x100, 0x121, 0x134)
OTHERS = (0x40, 0x140, 0x41, 0x44, 0x143, 0x200, 0x205, 0x300, 0x302)


def value(pid):
    return 3 if pid in (0x18B, 0x13D) else 0x41424344 if pid in (0x185, 0x187, 0x18A) else 7


for bank2 in (True, False):
    how = "bank 2" if bank2 else "bank 2 erased"
    a = App(bank2)
    check(f"{how}: the app booted by stock's constructors; b2_live() = {a.live}", a.live == (1 if bank2 else 0), a.live)
    # ---- pads and sequences
    a.scene = "edits"
    wrong = []
    for cid in PADS + SEQS:
        for pid in J3:
            got = a.chop_set(cid, pid, value(pid))
            if [(o, p, v) for _, c, o, p, v in got] != [(obj_of(cid), pid, value(pid))]:
                wrong.append((hex(cid), hex(pid), [(hex(o), hex(p), v) for _, c, o, p, v in got]))
    check(f"{how}: each of CYBERBOX's {len(J3)} settings on pads {[hex(c) for c in PADS]} and sequences "
          f"{[hex(c) for c in SEQS]}: one post, to that pad's (0xRRCC) / sequence's (0x1RRCC) object", not wrong, wrong[:4])
    # ---- everything else: nothing
    a.scene = "others"
    leaked = []
    for cid in OTHERS:
        for pid in J3:
            got = a.chop_set(cid, pid, value(pid))
            if got:
                leaked.append((hex(cid), hex(pid), [(hex(o), hex(p), v) for _, c, o, p, v in got]))
    check(f"{how}: the same {len(J3)} on the global cell 0x40 / 0x140, row 4, sections and FX: nothing posted", not leaked,
          leaked[:4])
    a.scene = "control"
    n = len(a.pushes)
    a.e.w32(STACK, 0)
    a.call(SET_PARAM, APP, a.ref(0x140), 0x181, 5)
    ctl = [(o, p, v) for _, c, o, p, v in a.pushes[n:]]
    check(f"{how}: ... where stock's set alone, given (0x140, Color 5), posts {[(hex(o), hex(p), v) for o, p, v in ctl]} "
          f"to the transport, which would set the song position", ctl == [(TRANSPORT, 0x181, 5)], ctl)
    a.scene = "live mode"
    got = [(o, p, v) for _, c, o, p, v in a.chop_set(0x40, 0x1F0, 1)]
    check(f"{how}: Live Mode (0x1f0) on the global cell posts as stock does: {[(hex(o), hex(p), v) for o, p, v in got]}",
          got == [(0x400, 0x1F0, 1)], got)
    a.chop_set(0x40, 0x1F0, 0)
    # ---- mode changes, a sequence's engine sync, names
    a.scene = "modes"
    for pos in (1, 2, 3, 0, 7, 8, 4, 0, 8, 6, 0):
        a.chop_set(0x00, 0x8B, pos)
    a.scene = "seq sync"
    for layer in range(4):
        a.call(0x080985A0, APP, a.ref(0x121), layer, count=50_000_000)
    a.scene = "names"
    if bank2:
        a.e.uc.mem_write(TEXT, b"KICK DRUM 01\0")
        for cid in (0x12, 0x121):
            st = a.call(0x08098D0C if cid < 0x100 else 0x08097CE8, APP, a.ref(cid), 0)
            a.call("name_set", st, TEXT, count=50_000_000)
    scenes = sorted({s for s, *_ in a.pushes})
    stray = [(s, hex(o), hex(p)) for s, c, o, p, v in a.pushes if p in J3 and s != "control"
             and not ((o >> 16) in (0, 1) and ((o >> 8) & 0xFF) < 4 and (o & 0xFF) < 5)]
    to_transport = [(s, hex(p)) for s, c, o, p, v in a.pushes if o == TRANSPORT and (p in J3 or p == 0x1F0)
                    and s != "control"]
    by_scene = {s: sum(1 for x in a.pushes if x[0] == s and x[3] in J3) for s in scenes}
    check(f"{how}: the whole run ({len(a.pushes)} posts; CYBERBOX's by scene {by_scene}): every post of one of JOEBOX "
          f"3's settings went to a pad or a sequence object, none to 0x400 / 0x401 / the transport 0x10400, and nothing "
          f"of CYBERBOX's or Live Mode's to the transport", not stray and not to_transport
          and by_scene.get("modes", 0) > 0 and by_scene.get("seq sync", 0) > 0, (stray[:4], to_transport[:4]))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
