"""A Slicer slice's Direction (2.6), whole firmware (fwrig.Sim: a real boot, the project loader, the engine's audio
blocks, the disk task, savexml): a Slicer pad on a streamed 20 s file, 20 slices, notes on it.

Checked:
  LOAD / SAVE: a preset.xml with slicedir0..7 on the pad (all 8 words: 118 of the store's 144; one negative: slice
    127 on Random) loads them into the pad's store through the loader's patched pad-cell call (0x08096e7c -> eqx_cell
    -> chop_dir_load) and saves them back unchanged; a project without them stores and saves none (and saves the
    pad's cell exactly as the no-words project does).
  THE ENGINE IGNORES THE IDS: P_DIR and the 8 words posted mid-run (message 0x39, as stock's set handler and the
    loader's re-send post them) to a Slicer's, a Sample pad's and a Clip pad's engine objects: all of SDRAM (every engine
    object) and the audio out (the Sample pad sounds) byte for byte the run without them. (An id the engine does act on,
    0x15f, changes the Slicer's object here: this check found it.)
  WITHOUT BANK 2 (payload erased): the words of a loaded project are dropped at a save (their names are bank 2's), and
    the project's other settings save as with bank 2.
  THE SPAWN'S MARK (stretch.h SEG_MARK): with every segment's +0x3d..+0x3f filled with 0x5a, the notes' spawns clear
    them (the patched word stores of FUN_08065290 / FUN_08065550, patches/filter.py), and nothing else in bank 1 or
    stock reads or writes them.
NOT run here: a Slicer slice SOUNDING in the whole firmware. This rig spawns the slice (FUN_08065550) but the class-B
render never reaches the segment reader (also with Sync off and the clock's playing flag set: the prototype's rig saw
the same, 0 reads), so audio identity is test_slicedir.py's (stock's reader, sample for sample).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import re
import struct

import fwrig

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {detail}"))
    fails += 0 if cond else 1


IDS = {k: int(v, 16) for k, v in re.findall(r"#define (P_DIRW\d|P_DIR)\s+(0x[0-9a-f]+)", open("src/chop/slicedir.h").read())}
WORDS = [IDS.get(f"P_DIRW{k}", 0) for k in range(8)]
SEC, NB = 20, 160
FILES = {"s0.wav": fwrig.wav16(48000 * SEC, seed=3)}
STORE = fwrig.APP + 0x1840 + 1 * 0xF0                    # pad (1, 0)
NOTES = [60, 62, 64, 72, 61]


def project(booted, words):
    x = booted.decode()
    m = re.search(r'<cell row="1" column="0" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
    prm = re.sub(r'\bcellmode="[^"]*"', 'cellmode="2"', m.group(2))
    prm = re.sub(r'\bdeftemplate="[^"]*"', 'deftemplate="0"', prm)     # a pad of its own, not the template
    prm = re.sub(r' slicersync="[^"]*"', '', prm) + ' slicersync="0"'     # Sync off: it plays at once
    prm = re.sub(r'\bquantsize="[^"]*"', 'quantsize="0"', prm)
    prm += "".join(f' slicedir{k}="{v}"' for k, v in sorted(words.items()))
    sl = "".join(f'<slice pos="{i * 48000}"/>' for i in range(SEC))
    x = x.replace(m.group(0), f'<cell row="1" column="0" layer="0" filename="\\\\Kit\\\\s0.wav" type="sample">\n'
                              f'{m.group(1)}<params {prm}/>\n{m.group(1)}<slices>{sl}</slices>\n')
    for c, mode in ((1, 0), (2, 1)):                     # a Sample pad and a Clip pad beside it, the same file
        m = re.search(rf'<cell row="1" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        prm = re.sub(r'\bcellmode="[^"]*"', f'cellmode="{mode}"', m.group(2))
        prm = re.sub(r'\bdeftemplate="[^"]*"', 'deftemplate="0"', prm)
        x = x.replace(m.group(0), f'<cell row="1" column="{c}" layer="0" filename="\\\\Kit\\\\s0.wav" type="sample">\n'
                                  f'{m.group(1)}<params {prm}/>\n')
    return x.encode()


def run(words, b2live=True, posts_at=None, booted=None):
    s = fwrig.Sim(fwrig.IMAGE, b2live, dict(FILES))
    assert s.ok
    if booted is None:
        booted = s.save_project()[2]
    s.settle(5)
    assert s.request_load(project(booted, words))[0]
    for _ in range(80):
        assert s.step(gui=True), s.b.crashes
    e, uc = s.e, s.uc
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R3
    played = set()
    uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: played.add(u.reg_read(UC_ARM_REG_R3)), begin=0x08065550, end=0x08065550)
    stored = {k: s.setting(STORE, WORDS[k]) for k in range(8)}
    h, loud = hashlib.sha256(), 0
    pads = []
    uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: pads.append(u.reg_read(UC_ARM_REG_R0)), begin=0x08065550, end=0x08065550)
    # every segment's +0x3d..+0x3f (stretch.h SEG_MARK's bytes) of the class B pads that played (Slicer, Clip): filled
    # with 0x5a after the first block, every access from then on recorded by pc (only the two spawns' word stores and
    # bank 2 may touch them), and read back at the end
    from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_PC
    seen, touch, spawned = set(), {}, []

    def pad_mem(u, access, addr, size, value, p):
        for k in range(size):
            o = addr + k - p - 0x30
            if 0 <= o < 0x1C0 and o % 0x70 in (0x3D, 0x3E, 0x3F):
                pc = u.reg_read(UC_ARM_REG_PC)
                touch[pc] = touch.get(pc, 0) + 1

    for at in (0x08065318, 0x080656D4):          # the spawns' flag store: the segment it clears
        uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: spawned.append(a), begin=at, end=at)
    uc.ctl_flush_tb()
    for b in range(NB):
        if b == 1:
            for p in sorted(set(pads)):
                seen.add(p)
                for i in range(4):
                    uc.mem_write(p + 0x30 + i * 0x70 + 0x3D, b"\x5a\x5a\x5a")
                uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, pad_mem, p, p + 0x30, p + 0x1F0)
        if b % 32 == 0:
            k = b // 32
            if b:
                for c in range(3):
                    s.pad_msg(0x43, 1, c, NOTES[k - 1], 0)
            s.pad_msg(0x42, 1, 0, NOTES[k], 100)
            s.pad_msg(0x42, 1, 1, NOTES[k], 100)
            s.pad_msg(0x42, 1, 2, NOTES[k], 100)
        if posts_at is not None and b == posts_at:
            for code in (0x100, 0x101, 0x102):           # the Slicer, the Sample pad, the Clip pad
                for pid in [IDS["P_DIR"]] + WORDS:
                    uc.mem_write(fwrig.SCRATCH + 0x700, struct.pack("<B3xIIIiI", 0x39, 0, code, pid, 0x55555555, 0) + bytes(8))
                    assert s.call(0x08051738, s.bus(), fwrig.SCRATCH + 0x700)[0]
        assert s.audio_block(), s.b.crashes
        o = s.out()
        h.update(o)
        loud += any(o)
        assert s.disk_step(), s.b.crashes
        if b % 4 == 0:
            assert s.gui_frame(), s.b.crashes
    eng = hashlib.sha256(bytes(uc.mem_read(0xC0000000, 0x4000000))).hexdigest()[:16]   # all of SDRAM: every engine object
    saved = s.save_project()[2].decode()
    cell = re.search(r'<cell row="1" column="0" layer="0"[^>]*>\n *<params ([^\n]*)/>', saved)
    got = {int(k): int(v) for k, v in re.findall(r'\bslicedir(\d)="(-?\d+)"', cell.group(1))} if cell else None
    pad_bytes = [bytes(uc.mem_read(p + 0x30 + i * 0x70 + 0x3D, 3)) for p in sorted(seen) for i in range(4)]
    return dict(touch=touch, spawned=spawned, pad_bytes=pad_bytes, sha=h.hexdigest()[:16], loud=loud, stored=stored, saved=got, booted=booted, played=sorted(played), eng=eng,
                cellxml=re.sub(r' slicedir\d="-?\d+"', "", cell.group(1)) if cell else None, count=s.e.r16(STORE + 0xA),
                cap=s.e.r16(STORE + 0xC))


def signed(v):
    return v - (1 << 32) if v >> 31 else v


A = run({})
check("a project without Directions: none stored, none saved", A["stored"] == {k: 0 for k in range(8)} and A["saved"] == {},
      (A["stored"], A["saved"]))
print(f"     slices the notes spawned: {A['played']}; the pad's store {A['count']} / {A['cap']}")
check("the notes spawn slices (FUN_08065550)", A["played"] and all(0 <= k < SEC for k in A["played"]), A["played"])
others = {hex(pc): n for pc, n in A["touch"].items() if pc not in (0x08065318, 0x080656D4) and pc < 0x08100000}
check(f"the segments' +0x3d..+0x3f: touched only by the two spawns' word stores and bank 2 ({len(A['spawned'])} spawns "
      f"through them; pcs {sorted(hex(p) for p in A['touch'])})", A["spawned"] and not others, others)
check(f"... and every segment a spawn took reads 0 there (or bank 2's first-read mark at +0x3f), the others still 0x5a "
      f"({sorted(set(b.hex() for b in A['pad_bytes']))})",
      all(b in (b"\x5a\x5a\x5a", b"\0\0\0", b"\0\0\1") for b in A["pad_bytes"]) and
      any(b != b"\x5a\x5a\x5a" for b in A["pad_bytes"]), A["pad_bytes"])
w = {}
for k in range(128):                        # all 8 words: Reversed / Glitch / Random in turn, slice 127 Random
    w[k >> 4] = w.get(k >> 4, 0) | ((1 + k % 3) << ((k & 15) * 2))
w[7] |= 3 << 30
words = {k: signed(v) for k, v in w.items()}
B = run(words, booted=A["booted"])
check(f"load: the 8 words land in the pad's store as written, which leaves the pad filter's and delay's 9 places free (2.10) and 2.12's 10 ({B['count']} / {B['cap']})",
      {k: signed(v) for k, v in B["stored"].items()} == words and B["count"] == 118 == A["count"] + 8 and B["cap"] == 144,
      (B["stored"], B["count"], B["cap"]))
check(f"save: the same words back, the negative one too ({B['saved']})", B["saved"] == words, B["saved"])
check("save: the rest of the pad's cell as the no-words project saves it", B["cellxml"] == A["cellxml"])
P = run({}, posts_at=50, booted=A["booted"])
check(f"the 9 ids posted mid-run (value 0x55555555) to the Slicer's, the Sample pad's and the Clip pad's engine objects: all "
      f"of SDRAM ({P['eng']}) and the audio ({P['sha']}, {A['loud']} blocks sounding) as without them",
      P["eng"] == A["eng"] and P["sha"] == A["sha"] and A["loud"] > NB // 2,
      ((P["eng"], A["eng"]), (P["sha"], A["sha"])))
N = run(words, b2live=False, booted=A["booted"])
check(f"without bank 2: a save drops the words ({N['saved']}), the rest of the cell as with bank 2",
      N["saved"] == {} and N["cellxml"] == A["cellxml"], (N["saved"],))
print(f"{fails} failed")
sys.exit(1 if fails else 0)
