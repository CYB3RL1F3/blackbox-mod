"""The rig of test_fxfile.py and test_fxfile_bad.py (one FX as a file, src/fxfile.c): slrig.py's (the firmware booted, an exFAT card behind
its own FatFs), its stand-ins left out for this kind: fx_snap, fx_write, fx_read, fx_begin are the build's own. An FX is 0..3."""
from emu import RET
from slrig import *  # noqa: F401,F403
import slrig as R

FX, FXK = 4, 0x200                                        # saveload.h: SL_K_FX, its ids 0x200 | the FX
ROWS, TYPES, LISTS = (0, 1, 3, 4), ("delay", "reverb", "null", "null"), (0x197, 0x198, None, None)
SENDS = {0x150 + i for i in range(12)} | {0x177 + i for i in range(4)}      # the pads' FX 3 / FX 4 sends (fx34.c send_id)
EQ_ROW = 2
PARAM, MODPOST, REG = 0x0804C59C, 0x0804C6D4, w32(w32(0x0808E364))          # a knob's value, a slot's, to the engine; the ids' table
if "fx_begin" not in S:
    print("FAIL this build saves and loads no FX (fx_begin)")
    sys.exit(1)


def cell(k):
    return APP + 0x2FC0 + 0x18 * (ROWS[k] if k != "eq" else EQ_ROW)


def knobs(k):
    """the FX's settings now: id -> value"""
    a = cell(k)
    n, p = struct.unpack("<H", uc.mem_read(a + 0xA, 2))[0], w32(a + 4)
    return {struct.unpack_from("<H", b)[0]: struct.unpack_from("<i", b, 4)[0] for b in (bytes(uc.mem_read(p + 8 * i, 8)) for i in range(n))}


def slots(k):
    """its MOD slots: [(target, slot, source, amount)]"""
    a = cell(k)
    n, p = struct.unpack("<H", uc.mem_read(a + 0x14, 2))[0], w32(a + 0x10)
    return sorted((d, t, src, am) for am, src, d, t in (struct.unpack("<iHHh", uc.mem_read(p + 12 * i, 10)) for i in range(n)))


def all_now():
    return [(knobs(k), slots(k)) for k in (0, 1, 2, 3, "eq")]


def own(k):
    """... without the pads' sends"""
    return {i: v for i, v in knobs(k).items() if i not in SENDS}, slots(k)


def par(i):
    """an id's row of the table -> its xml name, its lowest and highest value"""
    a = REG + 0x1C * i
    xml = bytes(uc.mem_read(w32(a + 0x18), 32)).split(b"\0")[0].decode()
    return (xml, 0, e.r32(a + 0xC) - 1) if w32(a + 8) else (xml, e.r32(a + 0x10), e.r32(a + 0x14))


def turn(k, i, v):
    s.setting(cell(k), i, v)


def slot(k, dest, n, src, amount):
    uc.mem_write(SCR + 0x600, struct.pack("<iHHh", amount, src, dest, n))
    s.call(0x08094A98, cell(k), SCR + 0x600, on="gui")


def fsave(k, stem="x", folder="\\FX", how=KEEP):
    r = save(FX, FXK | k, folder, stem, how)
    return finish() if r == WAIT else dict(status=r, name="")


def task(fn, *args):
    """fn(args), a symbol or an address, below the GUI task's own frame -> r0. More than 32 messages wait in the engine's queue: the GUI waits for the audio
    task, as on the unit (s.call would wait for ever)"""
    saved = uc.context_save()
    uc.context_restore(s.tasks["gui"]["ctx"])
    for reg, v in zip((R.UC_ARM_REG_R0, R.UC_ARM_REG_R1, R.UC_ARM_REG_R2), args):
        uc.reg_write(reg, v & 0xFFFFFFFF)
    uc.reg_write(R.UC_ARM_REG_SP, (uc.reg_read(R.UC_ARM_REG_SP) - 0x400) & ~7)
    uc.reg_write(R.UC_ARM_REG_LR, RET | 1)
    pc, skip = S[fn] if isinstance(fn, str) else fn, False
    for _ in range(200):
        s.running, s.yielded, s.skip_yield = "gui", False, skip
        uc.emu_start(pc | 1, RET, count=60_000_000)
        s.running = None
        pc = uc.reg_read(UC_ARM_REG_PC)
        if not s.yielded:
            break
        ctx = uc.context_save()
        assert s.audio_block(), s.b.crashes
        uc.context_restore(ctx)
        skip = True
    assert pc == RET, (fn, hex(pc), s.b.crashes)
    r = uc.reg_read(R.UC_ARM_REG_R0)
    uc.context_restore(saved)
    return r


def ends(limit=60):
    """disk passes, GUI frames and audio blocks until the request has ended -> its result"""
    for _ in range(limit):
        assert s.step(), s.b.crashes
        r = result()
        if r:
            assert s.audio_block(), s.b.crashes
            return r
    raise AssertionError("the request did not end")


def fload(k, path):
    r = load(FX, FXK | k, path)
    return ends() if r == WAIT else dict(status=r, name="")


def undo(k):
    r = task("fx_undo", k)
    assert s.audio_block(), s.b.crashes
    return r


def can(k):
    return gui("fx_can_undo", k)


ROOM_B = 4096


def bench(**files):
    """a card with a file of 4 KB for each FX, \\FX\\t.fx1 .. .fx4, that doc() writes over in its place"""
    return new_card({**{f"\\FX\\t.fx{k + 1}": b" " * ROOM_B for k in range(4)}, **{p: d for p, d in files.get("files", {}).items()}})


def doc(k, data):
    """this text loaded on FX k (blanks after it, to the file's size) -> the result's status"""
    img = ON_IT[0].img
    img.put(img._find(f"\\FX\\t.fx{k + 1}")[0], data + b" " * (ROOM_B - len(data)))
    return fload(k, f"\\FX\\t.fx{k + 1}")["status"]


def xml(k, body="", mods="", row=None, layer=3, typ=None):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<document><session version="2"><cell row="%s" layer="%s" type="%s"><params %s/>%s</cell>'
            '</session></document>' % (ROWS[k] if row is None else row, layer, typ or TYPES[k], body, mods)).encode()


class Posts:
    """what goes to the engine's FX cells while it is open: [(row, id, value)], and the slots' posts counted; .o: to other cells"""

    def __enter__(self):
        self.k, self.m, self.o = [], [], []
        reg = lambda n: uc.reg_read(n)  # noqa: E731
        self.h = [uc.hook_add(UC_HOOK_CODE, lambda *_: (self.k if reg(R.UC_ARM_REG_R1) >> 16 == 3 else self.o).append((
                              reg(R.UC_ARM_REG_R1) >> 8 & 0xFF, reg(R.UC_ARM_REG_R2),
                              (reg(R.UC_ARM_REG_R3) ^ 1 << 31) - (1 << 31))), begin=PARAM, end=PARAM),
                  uc.hook_add(UC_HOOK_CODE, lambda *_: self.m.append(1), begin=MODPOST, end=MODPOST)]
        uc.ctl_flush_tb()
        return self

    def __exit__(self, *_):
        for h in self.h:
            uc.hook_del(h)
        uc.ctl_flush_tb()
