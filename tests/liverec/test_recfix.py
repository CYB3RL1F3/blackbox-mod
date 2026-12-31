"""Recording notes into a PLAYING sequence, end to end on the whole firmware (fwrig.Sim: a real boot, the audio / disk /
GUI tasks), CYBER2.6 (src/seqs/seqfix.c seq_set).

Stock's path, as the rig drives it: the sequence's piano roll opened (the app's selection + set_screen 0x12, as
test_stepmod.py's Unit), REC on (the engine's + 0x143 and the app's + 0x8cc1 through stock's REC press FUN_080524cc; the
controller then sets the sequence's record target + 0x51, param 0x6e), the clock past 0, a pad hit posted as the Pads
screen posts it (FUN_0804c61c: note 0). The controller routes it to the sequence (FUN_0804f744), whose recorder
(FUN_0805c810) stamps it and posts it up; the app (FUN_080a02c0, GUI task) puts it in its pattern and, at the release,
sends it to the engine with its length: the note-seq's add / update (seq_set). Pad (0,2) holds a click.
2.5 / the base: seqfix's grace rule took the note (stamped at the press, a few blocks behind the playhead) as "placed a
hair behind the playhead" and played it at once: a second hit at the release. Now: one hit (the live one), the note
counted as played (index past it), as stock's sorted insert does; it sounds from the next pass (checked, bank 2 live).
Bank 2 erased: the same single hit (seqfix is bank 1).
NOT checked: the unit's timing (the release-to-add round trip is a GUI frame or two here).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

import fwrig
from emu import RET

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
TAG_REF, SEQ_VT = 0x080EAF38, 0x080D0744
PR, PC = 0, 2
REC_POST = 0x0805C946              # the recorder's post of the press (FUN_0805c810)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    fails += not ok


def click_wav():
    pcm = np.zeros((48000 // 3, 2), dtype="<i2")
    pcm[:4] = 30000
    pcm = pcm.tobytes()
    fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 2, 48000, 48000 * 4, 4, 16)
    body = b"WAVE" + fmt + struct.pack("<4sI", b"data", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(body)) + body


def run(b2live, next_pass=False):
    s = fwrig.Sim(fwrig.IMAGE, b2live, {"imp.wav": click_wav()})
    assert s.ok, s.b.crashes
    e, uc = s.e, s.uc
    e.stub(0x08069A94)                              # the transport's toggle-off: the boot's transport keeps running
    uc.ctl_flush_tb()
    s.settle(5)
    x = s.save_project()[2].decode()
    m = re.search(rf'<cell row="{PR}" column="{PC}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
    prm = re.sub(r'\bcellmode="[^"]*"', 'cellmode="0"', m.group(2))
    x = x.replace(m.group(0), f'<cell row="{PR}" column="{PC}" layer="0" filename="\\\\Kit\\\\imp.wav" type="sample">\n'
                  f'{m.group(1)}<params {prm}/>\n')
    mm = re.search(r'<cell row="(\d)" column="(\d)" layer="1" seqsublayer="0" type="noteseq">\n([^\n]*)\n', x)
    sr, sc, line = int(mm.group(1)), int(mm.group(2)), mm.group(3)
    new = re.sub(r'\bseqstepmode="[^"]*"', 'seqstepmode="0"', line.replace('seqplayenable="0"', 'seqplayenable="1"'))
    x = x.replace(mm.group(0), mm.group(0).replace(line, new), 1)
    assert s.request_load(x.encode())[0]
    for _ in range(80):
        assert s.step(), s.b.crashes
    engine = s.bus()

    def tcall(fn, *args):
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        pc, skip = fn, False
        for _ in range(200):
            s.running, s.yielded, s.skip_yield = "gui", False, skip
            uc.emu_start(pc | 1, RET, count=80_000_000)
            s.running = None
            pc = uc.reg_read(UC_ARM_REG_PC)
            if not s.yielded:
                break
            ctx = uc.context_save()
            assert s.audio_block(), s.b.crashes
            uc.context_restore(ctx)
            skip = True
        assert pc == RET, (hex(fn), hex(pc))
        uc.context_restore(saved)

    for at in (0x10, 0x18):                         # the piano roll of the sequence, as test_stepmod.py opens it
        uc.mem_write(APP + at, struct.pack("<IH", TAG_REF, 0x100 | sr << 4 | sc))
    tcall(0x0809EAEC, APP, 2, 0, 0)
    for _ in range(2):
        assert s.step(), s.b.crashes
    tcall(0x0809EAEC, APP, 0x12, 0, 0)
    for _ in range(4):
        assert s.step(), s.b.crashes
    mem = bytes(uc.mem_read(0xC0000000, 0x2000000))
    seq, w, i = None, struct.pack("<I", SEQ_VT), 0
    while (i := mem.find(w, i)) >= 0:
        if i % 4 == 0 and struct.unpack_from("<I", mem, i + 0x18)[0] == (0x10000 | sr << 8 | sc):
            seq = 0xC0000000 + i
        i += 4
    raw = lambda: struct.unpack("<q", bytes(uc.mem_read(engine + 0x30, 8)))[0]
    n = 0
    while raw() < 1000 and n < 3000:                # the clock past 0 (the boot's transport starts below it)
        assert s.step(gui=n % 8 == 0), s.b.crashes
        n += 1
    for _ in range(2):                              # REC on, on both sides (stock's REC press, its own messages)
        if e.r8(engine + 0x143) and e.r8(APP + 0x8CC1):
            break
        s.call(0x080524CD, engine, 1, on="audio")
        s.call(0x080524CD, engine, 0, on="audio")
        for _ in range(6):
            assert s.step(), s.b.crashes
    st = dict(rec=(e.r8(engine + 0x143), e.r8(APP + 0x8CC1), e.r8(seq + 0x51)), posts=[], sets=[])
    uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: st["posts"].append(s.blocks), begin=REC_POST, end=REC_POST)
    ss = e.sym["seq_set"] & ~1

    def on_set(u, a, sz, d):
        if u.reg_read(UC_ARM_REG_R0) == seq:
            st["sets"].append(struct.unpack_from("<I", bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1) + 4, 4)))[0])
    uc.hook_add(UC_HOOK_CODE, on_set, begin=ss, end=ss)
    uc.ctl_flush_tb()
    out = []
    for b in range(60):
        if b == 5:
            s.pad_msg(0x42, PR, PC, 0, 100)
        if b == 25:
            s.pad_msg(0x43, PR, PC, 0, 0)
        assert s.step(), s.b.crashes
        out.append(np.frombuffer(s.out()[:0x800], dtype="<i4").astype(np.int64))
    pat = e.r32(seq + 0xC20) & 0xFFFFFFFF
    st["list"] = (e.r32(pat + 0x10), e.r32(pat + 0x14))
    later = []
    if next_pass:                                   # on to the same place in the next pass (3840 ticks)
        t1 = raw() + 3840 - 60 * 5 - 40
        while raw() < t1:
            assert s.step(gui=False), s.b.crashes
        for _ in range(120):
            assert s.step(gui=False), s.b.crashes
            later.append(np.frombuffer(s.out()[:0x800], dtype="<i4").astype(np.int64))
    sig = np.abs(np.concatenate(out))
    thr = max(1, int(sig.max() * 0.3))
    hits, last = [], -10**9
    for k in np.nonzero(sig > thr)[0]:
        if k - last > 400:
            hits.append(int(k) // len(out[0]))
        last = k
    st["hits"] = hits
    st["later"] = int(np.abs(np.concatenate(later)).max()) if later else None
    st["peak"] = int(sig.max())
    return st


for b2 in (True, False):
    tag = "bank 2 live" if b2 else "bank 2 erased"
    r = run(b2, next_pass=b2)
    check(f"{tag}: REC on (engine, app, the sequence's record target): {r['rec']}", r["rec"] == (1, 1, 1), r["rec"])
    check(f"{tag}: the press is recorded (the recorder's post in the hit's block) and reaches the sequence at the release "
          f"(seq_set {r['sets']})", r["posts"] and len(r["sets"]) == 1, (r["posts"], r["sets"]))
    check(f"{tag}: ONE hit, the live one (hits in blocks {r['hits']}: the base replayed the note at the release, block 26)",
          r["hits"] == [5], r["hits"])
    check(f"{tag}: the recorded note is in the playing pattern, counted as played (count, index) = {r['list']}",
          r["list"] == (1, 1), r["list"])
    if b2:
        check(f"{tag}: ...and it sounds on the next pass (peak {r['later']}, the live hit's {r['peak']})",
              r["later"] is not None and r["later"] >= r["peak"] // 2, (r["later"], r["peak"]))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
