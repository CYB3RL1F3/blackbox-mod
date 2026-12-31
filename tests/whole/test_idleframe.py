"""A GUI frame in which nothing happens costs at most what 2.7's did, on every main screen (2.8).

What runs once a frame (wavetable_b2.c wt_poll_b2 and all it calls) is paid on every page, and test_livebench.py's Main
page (0x18) has no room for it: 2.8's Clips Order look and .clip / .seq test, and the global store's one more entry
(stock's search for Theme walks past it), had made each frame 14 instructions dearer. wt_cache_step (wt_dsp.c) now looks
at the wanted tables only, not at all 20, which gives back more than that. This is the quick form of that check: one boot,
an empty unit, 9 settled frames a screen, all the GUI task's instructions, frame by frame against 2.7's (BASE: this script
on 2.7's tree, MEASURE=1). Bank 2 live; instructions, not cycles; Bottom to top, 2.7's order.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import shutil
import struct

if not shutil.which("arm-none-eabi-nm"):
    os.environ["PATH"] = os.path.expanduser("~/.local/arm-gnu-toolchain-15.2.rel1-darwin-arm64-arm-none-eabi/bin") + ":" + os.environ["PATH"]
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK

import fwrig
from fwrig import APP

SCREENS = ((0x02, None), (0x2C, None), (0x2E, None), (0x30, None), (0x25, None), (0x18, 0x21), (0x14, 0x00))
BASE = {0x02: [10260, 10043, 10043, 10043, 10043, 10043, 10043, 10043, 10043],
        0x2c: [9817, 9817, 9817, 9817, 9817, 9817, 9817, 9817, 9817],
        0x2e: [10437, 14059, 10437, 14059, 10437, 14059, 10437, 14059, 10437],
        0x30: [9971, 9971, 9971, 9971, 9971, 9971, 9971, 9971, 9971],
        0x25: [11841, 11841, 11841, 11841, 11841, 11841, 11841, 11841, 11841],
        0x18: [16679, 16679, 16679, 16679, 16679, 16679, 16679, 16679, 16679],
        0x14: [11699, 11699, 11699, 11699, 11699, 11699, 11699, 11699, 11699]}
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


s = fwrig.Sim(fwrig.IMAGE, True, {})
assert s.ok, s.b.crashes
e, uc = s.e, s.uc
s.settle(5)
if "gord_change" in e.sym:
    s.call(0x08093ECC, APP + 0x8C90, 0x196, 0, on="gui")    # Bottom to top
for _ in range(60):
    assert s.step(True), s.b.crashes
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
size, count = {}, [0]


def block(u, a, n, _):
    if s.b.stage == "gui":
        k = size.get((a, n))
        if k is None:
            k = size[(a, n)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, n)), a)) or 1
        count[0] += k


uc.hook_add(UC_HOOK_BLOCK, block)
uc.ctl_flush_tb()
got = {}
for sid, sel in SCREENS:
    if sel is not None:
        uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, sel))
        uc.mem_write(APP + 0x28, struct.pack("<H", sel))
    s.call(0x0809EAEC, APP, sid, 0, 0, 0, on="gui")
    r = []
    for _ in range(11):
        assert s.audio_block() and s.disk_step(), s.b.crashes
        count[0] = 0
        assert s.gui_frame(count=60_000_000), s.b.crashes
        s.steps += 1
        r.append(count[0])
    got[sid] = r[2:]
if os.environ.get("MEASURE"):
    print(got)
    sys.exit(0)
over = {hex(k): [(n, m) for n, m in zip(v, BASE[k]) if n > m] for k, v in got.items()}
most = max(n - m for k, v in got.items() for n, m in zip(v, BASE[k]))
check(f"a settled frame on {len(got)} screens (Pads, Sequence Grid, Mixer, FX, Tools, a pad's Main and Waveform pages) costs no "
      f"more than 2.7's ({most:+d} instructions in the nearest)", len(got) == len(BASE) and not any(over.values()), over)
print(f"{fails} failed")
sys.exit(1 if fails else 0)
