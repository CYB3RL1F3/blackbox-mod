"""TOOLS' bottom bar in the booted firmware (fwrig): the three labels' letters never run into each other.

The bar (FUN_080c5450) has three labels side by side: the card's free space (x 0..104), the load (106..211) and the
version (213..318), each centred in its rect and drawn without clipping. 2.5's first fix round put why bank 2 is off
("?2S": file verdict, try count, reason) in front of the load: "!?2S100/100%+9" ran 30 px into the version's letters.
Since then it follows the free space in the left label. Real code: the Tools screen opened as the GUI opens it
(FUN_0809eaec), cpu_tools composing from the meter's state (written at its entry), stock's labels drawing the text.
The version label holds "CYBER2.5" (a release name of eight characters; a dev build has a shorter one), the free
space stock's "117GB" (a 128 GB card). Each label's letters: the columns that change when its text alone is emptied.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

import fwrig
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR, \
    UC_ARM_REG_PC

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    fails += not ok


APP, RET = fwrig.APP, fwrig.RET
M, MAGIC = 0x2405FFD0, 0x43505534
PAIRED, UNPAIRED, LOOKED = 1, 2, 0x08
MARK, SCAN_MARK = 0x388003C8, 0x4E435332
s = fwrig.Sim(fwrig.IMAGE, True)
assert s.ok, s.b.crashes
s.settle(5)
e, uc = s.e, s.uc
r32 = lambda a: struct.unpack("<I", uc.mem_read(a, 4))[0]


def tcall(fn, *args, count=80_000_000):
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
    uc.context_restore(saved)
    assert pc == RET, hex(pc)


GUI = r32(0x24002E6C)
TOOLS = GUI + 0x1FA58                                 # the Tools view (FUN_0808be70's list: FUN_080c5450 at +0x1fa58)
LEFT, MID, VER = TOOLS + 0x174, TOOLS + 0xD4, TOOLS + 0x34
state = {}
e.stubs[0x0809BBF8] = lambda: e.ret(1)                # the card's free-space probe: answered, so cpu_tools runs


def at_tools(_u, _a, _s, _d):                         # cpu_tools(space_label, space): the meter as the case wants it
    uc.mem_write(uc.reg_read(UC_ARM_REG_R1), b"117GB\0")
    uc.mem_write(M, struct.pack("<I", MAGIC))
    uc.mem_write(M + 20, struct.pack("<H", 0))
    uc.mem_write(M + 28, struct.pack("<HHBBBB", state["avg"], state["peak"], 1, 1, state["late"], state["chk"]))
    uc.mem_write(MARK, struct.pack("<I", state["mark"]))


uc.hook_add(UC_HOOK_CODE, at_tools, begin=e.sym["cpu_tools"] & ~1, end=e.sym["cpu_tools"] & ~1)
texts = {}


def at_label(_u, _a, _s, _d):                         # every label text set: kept, or emptied for one label
    lab, txt = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)
    if lab in (LEFT, MID):
        texts[lab] = e.cstr(txt)
        if lab == state.get("blank"):
            uc.mem_write(txt, b"\0")


uc.hook_add(UC_HOOK_CODE, at_label, begin=0x080A3DEC, end=0x080A3DEC)
uc.mem_write(VER + 0x65, b"CYBER2.5\0")


def frame(blank=None):
    state["blank"] = blank
    tcall(0x0809EAEC, APP, 0x2C, 0, 0)                # away (the Sequence Grid), then Tools Main, as the GUI does
    for _ in range(3):
        assert s.step(), s.b.crashes
    tcall(0x0809EAEC, APP, 0x25, 0, 0)
    for _ in range(4):
        assert s.step(), s.b.crashes
    return bytes(uc.mem_read(r32(GUI + 0x274), 320 * 240))


def cols(a, b):
    return {i % 320 for i in range(len(a)) if a[i] != b[i] and 20 <= i // 320 < 60}


def bar(**case):
    state.update(case)
    full, no_mid, no_left = frame(), frame(MID), frame(LEFT)
    t = dict(texts)
    uc.mem_write(VER + 0x65, b"\0")
    no_ver = frame()
    uc.mem_write(VER + 0x65, b"CYBER2.5\0")
    return t, cols(full, no_mid), cols(full, no_left), cols(full, no_ver)


def span(c):
    return (min(c), max(c)) if c else None


# a heavy load: 85 % average, 99 % peak, 9 late blocks ("!85/99%+9"); before the fix the load label read "!?2S85/99%+9"
for what, chk, mark, want in (("paired", PAIRED | LOOKED | 1 << 4, 0, ("117GB", "85/99%+9")),
                              ("NOT paired (file ?, a SCANNING mark)", UNPAIRED | LOOKED | 3 << 4, SCAN_MARK, None)):
    t, mid, left, ver = bar(avg=850, peak=990, late=9, chk=chk, mark=mark)
    got = (t.get(LEFT), t.get(MID))
    if want:
        check(f"{what}: the labels read {want}", got == want, got)
    else:
        check(f"{what}: the load label is '!' + the load, the reason follows the free space ('117GB?<n>S')",
              got[1] == "!85/99%+9" and got[0].startswith("117GB?") and got[0].endswith("S") and len(got[0]) == 8, got)
    check(f"{what}: the load's letters {span(mid)} stay clear of the version's {span(ver)} and of the free space's "
          f"{span(left)}", mid and ver and left and max(mid) < min(ver) and max(left) < min(mid), (span(left), span(mid), span(ver)))
    check(f"{what}: the free space's letters {span(left)} stay inside its own label (x 0..104)",
          left and min(left) >= 0 and max(left) <= 104, span(left))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
