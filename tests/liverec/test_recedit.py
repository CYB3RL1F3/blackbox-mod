"""Live edits of the sequence REC records into, while it records, end to end on the whole firmware (fwrig.Sim: a real
boot, the audio / disk / GUI tasks), CYBER2.6 (src/seqs/seqfix.c seq_set).

The rig is test_recfix.py's: the sequence's piano roll opened, REC on (the engine's + 0x143, the app's + 0x8cc1 and the
sequence's record target + 0x51), Step Mode off, pad (0,2) a click; a pad hit at block 5, its release at block 25 (the
recorder posts the press, the app sends the note at the release, FUN_080a02c0 @0x080a074c). Then, still recording,
two live edits of that sequence, posted to the engine the way the roll and EUCLID post them (FUN_0804c798 from the GUI
task, the app word + 0x8cbc as r3, the layer on the stack): at block 32 a new note just ahead of the playhead, at
block 72 the recorded note itself moved just ahead of the playhead (an update by id, as EUCLID's BL rotation moves
one). Each is the next note to play, where stock's list rules count it as played.
Before (2.6 first cut): while + 0x51 was set every add / update kept stock's index, so both edits were silent this pass
(the hits of test_euclid_live.py's BL case went missing the same way). Now: the recorded note keeps stock's index
(one hit, the live one; no second hit at the release), and every other add or move gets the fix: both edits play on
time this pass. Bank 2 erased: the same (seqfix is bank 1).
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
ENG_OBJ, EV_POST = 0x2400A9C0, 0x0804C798         # the engine object stock passes; the add / update post
PR, PC = 0, 2
REC_POST = 0x0805C946                              # the recorder's post of the press (FUN_0805c810)
CLK = 0x38800700                                   # seqfix.c's "now" per cell: magic, then {seq, pad, int64 now} x 17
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


def run(b2live):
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

    def tcall(fn, *args, stack=()):
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        sp = (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7
        for k, v in enumerate(stack):
            uc.mem_write(sp + 4 * k, struct.pack("<I", v & 0xFFFFFFFF))
        uc.reg_write(UC_ARM_REG_SP, sp)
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
    cell_id = 0x10000 | sr << 8 | sc
    mem = bytes(uc.mem_read(0xC0000000, 0x2000000))
    seq, w, i = None, struct.pack("<I", SEQ_VT), 0
    while (i := mem.find(w, i)) >= 0:
        if i % 4 == 0 and struct.unpack_from("<I", mem, i + 0x18)[0] == cell_id:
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
    st = dict(rec=(e.r8(engine + 0x143), e.r8(APP + 0x8CC1), e.r8(seq + 0x51)), posts=[], sets=[], tags=[], tagged=0)
    st['cell'] = cell_id
    uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: st["posts"].append(s.blocks), begin=REC_POST, end=REC_POST)
    ss = e.sym["seq_set"] & ~1

    def on_set(u, a, sz, d):
        if u.reg_read(UC_ARM_REG_R0) == seq:
            st["sets"].append(struct.unpack_from("<I", bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1) + 4, 4)))[0])
            st["tags"].append(u.reg_read(UC_ARM_REG_R2))
    uc.hook_add(UC_HOOK_CODE, on_set, begin=ss, end=ss)
    st["evposts"] = 0
    uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: st.__setitem__("evposts", st["evposts"] + 1), begin=EV_POST, end=EV_POST)
    uc.ctl_flush_tb()

    def slot_now():
        k = (cell_id >> 6 | cell_id) & 15
        return struct.unpack("<q", bytes(uc.mem_read(CLK + 8 + 16 * k + 8, 8)))[0]

    def pattern():
        pat = e.r32(seq + 0xC20) & 0xFFFFFFFF
        return pat, (pat - (seq + 0x320)) // 0x48

    def note_at(pat, k):
        lst = struct.unpack("<IIIII", bytes(uc.mem_read(pat + 0xC, 20)))
        h = struct.unpack("<H", bytes(uc.mem_read(lst[0] + 2 * k, 2)))[0] & 0x3FFF
        pool = e.r32(lst[4]) & 0xFFFFFFFF
        return bytearray(uc.mem_read(pool + 0x18 * h, 0x18))

    def live_post(ev):                              # as the roll's add and EUCLID post one event (FUN_0804c798)
        pat, layer = pattern()
        uc.mem_write(SCRATCH + 0x900, bytes(ev))
        tcall(EV_POST, ENG_OBJ, cell_id, SCRATCH + 0x900, e.r32(APP + 0x8CBC), stack=(layer,))

    out, edits = [], {}
    tpb = None
    for b in range(110):
        if b == 5:
            s.pad_msg(0x42, PR, PC, 0, 100)
        if b == 25:
            s.pad_msg(0x43, PR, PC, 0, 0)
        if b in (32, 72):
            pat, _ = pattern()
            rel = slot_now() - struct.unpack("<q", bytes(uc.mem_read(pat + 0x38, 8)))[0]
            ev = note_at(pat, 0)                    # the recorded note (pitch, velocity, length: the click pad)
            if b == 32:                             # a new note, 10 blocks ahead of the playhead
                struct.pack_into("<I", ev, 0x0C, 0x7000)
            struct.pack_into("<I", ev, 4, rel + 10 * tpb)   # (at 72: the recorded note, moved there by id)
            edits[b] = rel + 10 * tpb
            live_post(ev)
        t0 = slot_now()
        assert s.step(), s.b.crashes
        if b == 20:
            tpb = slot_now() - t0
        out.append(np.frombuffer(s.out()[:0x800], dtype="<i4").astype(np.int64))
    pat, _ = pattern()
    st["list"] = (e.r32(pat + 0x10), e.r32(pat + 0x14))
    sig = np.abs(np.concatenate(out))
    thr = max(1, int(sig.max() * 0.3))
    hits, last = [], -10**9
    for k in np.nonzero(sig > thr)[0]:
        if k - last > 400:
            hits.append(int(k) // len(out[0]))
        last = k
    st["hits"], st["tpb"], st["edits"] = hits, tpb, edits
    return st


res = {}
for b2 in (True, False):
    tag = "bank 2 live" if b2 else "bank 2 erased"
    r = res[b2] = run(b2)
    check(f"{tag}: REC on (engine, app, the sequence's record target): {r['rec']}", r["rec"] == (1, 1, 1), r["rec"])
    check(f"{tag}: the press is recorded and reaches the sequence once at the release, with the cell's id as its word "
          f"(the recorder's), the two live edits with any other word (seq_set starts {r['sets']}, words "
          f"{[hex(t) for t in r['tags']]}, cell {hex(r['cell'])})",
          r["posts"] and len(r["sets"]) == 3 and r["tags"][0] == r["cell"] and all(t != r["cell"] for t in r["tags"][1:]),
          (r["posts"], r["sets"], r["tags"], r["cell"]))
    near = lambda b0: [h for h in r["hits"] if b0 < h <= b0 + 14]
    check(f"{tag}: the recorded note sounds ONCE, the live hit (hits in blocks {r['hits']}: none at the release, 25-31)",
          r["hits"] and r["hits"][0] == 5 and not [h for h in r["hits"] if 6 <= h <= 31], r["hits"])
    check(f"{tag}: a new note placed by a live edit just ahead of the playhead while REC records plays this pass "
          f"({r['tpb']} ticks a block, 10 blocks ahead: hits {near(32)} after block 32; 2.6's first cut: none)",
          len(near(32)) == 1, r["hits"])
    check(f"{tag}: the recorded note moved by id just ahead of the playhead (as EUCLID's BL moves one) plays this pass "
          f"(hits {near(72)} after block 72; 2.6's first cut: none)", len(near(72)) == 1, r["hits"])
    check(f"{tag}: no other hit (hits {r['hits']}: the live one, then one per edit)", len(r["hits"]) == 3, r["hits"])
    check(f"{tag}: the pattern holds the recorded note and the new one (count {r['list'][0]})", r["list"][0] == 2, r["list"])
    entry = open(fwrig.IMAGE, "rb").read()[0x0C798:0x0C79C]
    check(f"COST {tag}: the post FUN_0804c798 is stock's at its entry: 0 extra instructions on every post "
          f"({r['evposts']} posts: the recorder's and the two edits; entry bytes {entry.hex()})",
          r["evposts"] == 3 and entry == bytes.fromhex("10b58cb0"), (r["evposts"], entry.hex()))
check("bank 2 erased == bank 2 live: the same hits", res[True]["hits"] == res[False]["hits"],
      (res[True]["hits"], res[False]["hits"]))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
