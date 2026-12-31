"""A sequence's CC slots and FX3 / FX4's knobs on the screens that show what a MIDI controller plays (ccvis.c), under
Unicorn on the built image (test_ccvis.py's rig: its part before its checks, the whole firmware running).

 1. THE SEQUENCE PLAYER, unit-run: it runs only while a sequence plays, which the rig does not do, so its own code is run
    piece by piece. Stock's slot binder FUN_0804e7fc hands a destination the -1..1 CC copy only for Pitch / Filter (its
    bytes); the player's slot dispatch (vtable 0x080d0744 + 0x40 = 0x0805c108) binds Step Count, Step Len and Transpose
    and nothing else a sequence has (Duty Cycle, Quant Size, Pitch, Velocity). A player built in RAM by stock's
    constructor FUN_0805c518, its slots bound through that dispatch to entries of stock's CC table (the MIDI object's
    getter FUN_0804f534, the 0..1 copy), amounts as the binder makes them (amount / 1000): over many cases (settings,
    1 to 3 slots, amounts of both signs, CC values 0..127) Step Count as stock's own instructions play it (0x0805dd00 ..
    0x0805dd30 run: its sum, fused x 512 onto the pattern's count, 1..512) and Step Len as FUN_0805cac0 plays it (the
    step's ticks) equal what ccvis.c's ccv_heard says, to the step / the tick. Transpose: no knob of these screens.
 2. THE SCREENS: sequence (0,0) with CC slots on Step Len and Step Count (layer 0, the active one): its sequence screen
    (screen 0x1f, view 0x080f0f50: four corner knobs) and its step screen (screen 0x17, view 0x080f0084). 2.7: the CCs
    move the two knobs (ccabs.c: Step Len CC 64 -> the list's middle, Step Count CC 127 -> 256), drawn with their
    settings as stock draws a setting (no cyan), on both screens as the image without ccv_frame draws them (the step
    screen takes them from the set path, the sequence screen's knobs get them from ccabs.c), every knob's vtable stock's;
    after the frame every knob byte for byte the stubbed image's; the ref ccvis.c reads is the view's.
 3. FX3 / FX4: ccv_heard for the eight knobs = clamp(setting + (hi - lo) x amount x CC, lo, hi), rounded (fx34.h's
    FX34_MOD_TARGETS), and FX3's knob page (ref 0x330) with a CC slot on Crush: drawn heard in cyan, the stubbed none.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import random
import re
import struct

import numpy as np

_rig = open("tests/modulation/test_ccvis.py").read()
exec(compile(_rig.split("# ---------------------------------------------------------------- 1. the table")[0], "tests/modulation/test_ccvis.py",
             "exec"))

A = fwrig.arm_const
SEQ = 0xFE
SEQ_SLOTS = [("notesteplen", 0x85, 60, 1000), ("notestepcount", 0x86, 61, 300)]
_wm = Unit.with_mods


def with_seq(booted):
    x = _wm(booted).decode()
    m = re.search(r'<cell row="0" column="0" layer="1" seqsublayer="0" type="noteseq">\n( *)<params [^\n]*/>\n', x)
    x = x.replace(m.group(0), m.group(0) + "".join(f"{m.group(1)}{slot(n, 'midicc', a, 0, c)}\n" for n, _, c, a in SEQ_SLOTS))
    m = re.search(r'<cell row="3" layer="3" type="null">\n( *)<params[^\n]*/>\n', x)
    x = x.replace(m.group(0), m.group(0) + f"{m.group(1)}{slot('fx3crush', 'midicc', 500, 0, 62)}\n")
    return x.encode()


Unit.with_mods = staticmethod(with_seq)
fb = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]  # noqa: E731

# ---------------------------------------------------------------- 1. the sequence player, unit-run
u = Unit(True)
e, uc, s = u.e, u.uc, u.s
fw = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
at = lambda a, n: fw[a - 0x08040000:a - 0x08040000 + n]  # noqa: E731
check("stock's binder FUN_0804e7fc: the -1..1 CC copy only for Pitch (0x5c) and Filter (0xc8) (cmp r6, #0x5c; it ne; "
      "cmpne r6, #0xc8 @0x0804e822), the amount / 1000.0 (its literal); the player's vtable + 0x40 is its dispatch "
      "0x0805c108; Step Count's scale 512.0 (FUN_0805d8c4's literal) and its fused vfma @0x0805dd14",
      at(0x0804E822, 6) == bytes.fromhex("5c2e18bfc82e") and at(0x0804E88C, 4) == struct.pack("<f", 1000.0) and
      at(0x080D0784, 4) == struct.pack("<I", 0x0805C109) and at(0x0805DBDC, 4) == struct.pack("<f", 512.0) and
      at(0x0805DD14, 4) == bytes.fromhex("a0ee098a"))
OBJ, PAT, OUT, STK = RAM + 0x30000, RAM + 0x32000, RAM + 0x32100, RAM + 0x3F000
MIDI = e.r32(0x240445D0) & 0xFFFFFFFF
box = {}
uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: uc_.reg_write(A.UC_ARM_REG_S0, fb(box["amt"])), begin=0x0805C108,
            end=0x0805C108)
SUMS = {0x86: 0x278, 0x85: 0x2AC, 0x87: 0x2E0}


def player(steplen, steps, slots, dest):
    """a player from stock's constructor, its pattern (Step Len index, Step Count), slots [(amount, cc, value)] bound"""
    assert s.call(0x0805C518, OBJ)[0]
    uc.mem_write(PAT, struct.pack("<II", steplen, steps))
    e.w32(OBJ + 0xC20, PAT)
    for i, (amt, num, val) in enumerate(slots):
        ent = s.call(0x0804F534, MIDI, 0x8000 | num, 0)[1] & 0xFFFFFFFF
        uc.mem_write(ent + 4, struct.pack("<f", val))
        box["amt"] = float(np.float32(amt) / np.float32(1000.0))
        s.call(0x0805C108, OBJ, ent, dest, i)


def heard(slots, dest, v):
    uc.mem_write(SCRATCH + 0xC40, b"".join(struct.pack("<iHHHH", amt, 0x8000 | num, dest, 0, 0) for amt, num, _ in slots))
    uc.mem_write(SCRATCH + 0xC00, bytes(0x10) + struct.pack("<IH", SCRATCH + 0xC40, len(slots)) + bytes(10))
    uc.mem_write(SCRATCH + 0x900, bytes(4))
    has = s.call(e.sym["ccv_heard"], SCRATCH + 0xC00, SEQ << 16 | dest, v, SCRATCH + 0x900)[1] if "ccv_heard" in e.sym else 0
    return struct.unpack("<i", uc.mem_read(SCRATCH + 0x900, 4))[0] if has else None


def steps_played():
    uc.reg_write(A.UC_ARM_REG_R11, OBJ)
    uc.reg_write(A.UC_ARM_REG_S18, fb(512.0))
    uc.reg_write(A.UC_ARM_REG_SP, STK)
    uc.emu_start(0x0805DD00 | 1, 0x0805DD30)
    return uc.reg_read(A.UC_ARM_REG_R7)


def ticks(steplen):
    s.call(0x0805CAC0, OUT, OBJ)
    return struct.unpack("<q", uc.mem_read(OUT, 8))[0]


player(0, 16, [], 0x85)
base = [e.r32(OBJ + o + 0x24) for o in SUMS.values()]
bound = {}
for dest in (0x00, 0x46, 0x49, 0x5C, 0x85, 0x86, 0x87):
    player(0, 16, [(1000, 100, 0.5)], dest)
    bound[dest] = [e.r32(OBJ + o + 0x24) - b for o, b in zip(SUMS.values(), base)]
check("the player's dispatch binds Step Len, Step Count and Transpose, each into its own sum, and none of Velocity, "
      "Quant Size, Duty Cycle, Pitch (a sequence's other destinations)",
      bound == {0x00: [0, 0, 0], 0x46: [0, 0, 0], 0x49: [0, 0, 0], 0x5C: [0, 0, 0], 0x85: [0, 1, 0], 0x86: [1, 0, 0],
                0x87: [0, 0, 1]}, bound)
rng = random.Random(7)
VALS = [0, 1, 2, 9, 37, 63, 64, 65, 100, 126, 127]
bad, n_cmp, moved = [], 0, 0
for k in range(400):
    dest = (0x86, 0x85)[k & 1]
    v = rng.choice((1, 2, 16, 64, 200, 256)) if dest == 0x86 else rng.randrange(15)
    slots = [(rng.choice((-1000, -700, -333, -50, 50, 120, 333, 500, 700, 1000)), 100 + i,
              float(np.float32(rng.choice(VALS) * 128 / 16383))) for i in range(rng.randint(1, 3))]
    player(v if dest == 0x85 else 0, v if dest == 0x86 else 16, slots, dest)
    h = heard(slots, dest, v)
    if dest == 0x86:
        eng, want = steps_played(), h
    else:
        eng = ticks(v)
        want = None
        if h is not None:
            player(h, 16, [], dest)
            want = ticks(h)
    n_cmp += 1
    moved += h is not None and h != v
    if h is None or eng != want:
        bad.append((hex(dest), v, slots, eng, h, want))
check(f"ccv_heard = the player's own Step Count (its instructions run) and Step Len (FUN_0805cac0's ticks) over {n_cmp} "
      f"cases ({moved} of them moved off the setting)", not bad and moved > 100, bad[:4])
check("Transpose (no knob of these screens shows it): not followed",
      heard([(1000, 100, 0.5)], 0x87, 0) is None)

# ---------------------------------------------------------------- 3. FX3 / FX4: the table
FX34 = [(0x166, 1, 16), (0x167, 0, 1000), (0x168, 0, 1000), (0x169, -24000, 12000), (0x16A, 0, 69), (0x16B, 0, 1000),
        (0x16C, -950, 950), (0x16D, 0, 53)]
bad = []
for pid, lo, hi in FX34:
    for v, amt, val in ((lo, 1000, 0.5), (hi, -700, 0.99231), ((lo + hi) // 2, 333, 0.25), ((lo + hi) // 2, -1000, 1.0)):
        uc.mem_write(SCRATCH + 0xC40, struct.pack("<iHHHH", amt, 0x8000 | 100, pid, 0, 0))
        uc.mem_write(SCRATCH + 0xC00, bytes(0x10) + struct.pack("<IH", SCRATCH + 0xC40, 1) + bytes(10))
        ent = s.call(0x0804F534, MIDI, 0x8000 | 100, 0)[1] & 0xFFFFFFFF
        uc.mem_write(ent + 4, struct.pack("<f", val))
        uc.mem_write(SCRATCH + 0x900, bytes(4))
        has = s.call(e.sym["ccv_heard"], SCRATCH + 0xC00, 0xFF << 16 | pid, v & 0xFFFFFFFF, SCRATCH + 0x900)[1]
        got = struct.unpack("<i", uc.mem_read(SCRATCH + 0x900, 4))[0]
        x = v + (hi - lo) * float(np.float32(amt) * np.float32(0.001) * np.float32(val))
        want = max(lo, min(hi, int(x + 0.5) if x >= 0 else -int(-x + 0.5)))
        if not has or got != want:
            bad.append((hex(pid), v, amt, val, got if has else None, want))
check("FX3 / FX4: ccv_heard for the eight knobs = clamp(setting + (hi - lo) x amount x CC, lo, hi), rounded (fx34.h "
      "FX34_MOD_TARGETS)", not bad, bad[:4])


# ---------------------------------------------------------------- 2. the screens (and FX3's knob page)
def open_cell(w, ref, scr, refs=None):
    w.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, ref))
    w.uc.mem_write(APP + 0x28, struct.pack("<H", ref))
    h = w.uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: refs is not None and refs.add(uc_.reg_read(A.UC_ARM_REG_R1)),
                      begin=0x08097CE8, end=0x08097CE8)   # stock's sequence store getter: the ref it is handed
    w.s.call(0x0809EAEC, APP, scr, 0, 0)
    w.steps(4)
    w.uc.hook_del(h)
    return w.view()


def scenario(clean):
    w = Unit(True, clean)
    out = {"store": w.e.r32(APP + 0x1C00 + 0x10) & 0xFFFFFFFF}
    for key, scr, knob0, step, vt in (("sq", 0x1F, 0x728, 0x2E0, 0x080F0F50), ("ss", 0x17, 0xB68, 0x328, 0x080F0084)):
        refs = set()
        v = open_cell(w, 0x100, scr, refs)
        out[key + "_ref"] = sorted(a - v for a in refs if 0 <= a - v < 0x10000)
        out[key + "_before"] = w.labels_drawn(1, 0)
        w.midi(cc(0, 60, 64), cc(0, 61, 127))
        w.steps(3)
        ks = [v + knob0 + i * step for i in range(4)]
        out[key + "_vt"] = w.e.r32(v) & 0xFFFFFFFF
        out[key + "_ids"] = [w.e.r32(k + 0x14) for k in ks]
        out[key + "_labels"] = w.labels_drawn(1, 0) + w.labels_drawn(0, 1)
        out[key + "_knobs"] = [bytes(w.uc.mem_read(k + 4, step - 4)) for k in ks]
        out[key + "_kvt"] = [w.e.r32(k) & 0xFFFFFFFF for k in ks]
        out[key + "_set"] = (w.setting(APP + 0x1C00, 0x85), w.setting(APP + 0x1C00, 0x86))
        w.midi(cc(0, 60, 0), cc(0, 61, 0))
        w.steps(2)
    st = APP + 0x1C00
    out["set"] = (w.setting(st, 0x85), w.setting(st, 0x86))
    v = open_cell(w, 0x330, 0x23)
    w.midi(cc(0, 62, 127))
    w.steps(3)
    big = [v + 0x490 + i * 0x3D0 for i in range(8)]
    out["fx_ids"] = [w.e.r32(k + 0x94) & 0xFFFF for k in big]
    out["fx_labels"] = w.labels_drawn(1, 0) + w.labels_drawn(0, 1)
    out["fx_big"] = [bytes(w.uc.mem_read(k + 4, 0x3D0 - 4)) for k in big]
    out["fx_crush"] = w.setting(APP + 0x2FC0 + 3 * 0x18, 0x167)
    return out


r, c = scenario(False), scenario(True)
cy = lambda labs: sorted({t for t, col in labs if col == 5})  # noqa: E731
names = [e.cstr(e.r32(0x080ECAA8 + 4 * i) & 0xFFFFFFFF) for i in range(15)]   # Step Len's list
want_len, want_cnt = 7, 256                      # ccabs.c's law: CC 64 -> 0 + (14 - 0) / 2; CC 127 -> the top (1..256)
for key, name in (("sq", "sequence screen (screen 0x1f, view 0x080f0f50)"), ("ss", "step screen (screen 0x17, view 0x080f0084)")):
    drv = [i for i, x in enumerate(r[key + "_ids"]) if x in (0x85, 0x86)]
    txt = {t for t, col in r[key + "_labels"]}
    ctxt = {t for t, col in c[key + "_labels"]}
    same = set(r[key + "_labels"]) == set(c[key + "_labels"])
    how = "as the image without this draws them"
    check(f"the {name}: knobs {[hex(x) for x in r[key + '_ids']]}; 2.7: CC60 = 64 / CC61 = 127 move Step Len to "
          f"{names[want_len]} and Step Count to {want_cnt} (settings {r[key + '_set']}, the same in the image without "
          f"this), drawn with them, white, no value in cyan ({how}); the ref ccvis.c reads (view + {r[key + '_ref']} + "
          f"4) is the one the view hands stock's store getter FUN_08097ce8",
          r[key + "_vt"] == {"sq": 0x080F0F50, "ss": 0x080F0084}[key] and len(drv) == 2 and
          r[key + "_ref"] == [{"sq": 0x12A8, "ss": 0x34}[key]] and r[key + "_set"] == c[key + "_set"] == (want_len, want_cnt)
          and any(names[want_len] in t for t in txt) and any(str(want_cnt) in t for t in txt) and
          not cy(r[key + "_before"]) and not cy(r[key + "_labels"]) and not cy(c[key + "_labels"]) and
          same and any(names[want_len] in t for t in ctxt) and any(str(want_cnt) in t for t in ctxt),
          (r[key + "_ids"], r[key + "_set"], sorted(txt)[:12], sorted(ctxt)[:12], cy(r[key + "_labels"])))
    vts = "every vtable word stock's"
    check(f"... after the frame every knob of the {name.split(' (')[0]} byte for byte the stubbed image's; {vts}",
          r[key + "_knobs"] == c[key + "_knobs"] and
          r[key + "_kvt"] == c[key + "_kvt"],
          [i for i, (a, b) in enumerate(zip(r[key + "_knobs"], c[key + "_knobs"])) if a != b])
check(f"FX3's knob page (ref 0x330, knobs {[hex(x) for x in r['fx_ids'][:4]]}): Crush ({r['fx_crush']}) with its CC at "
      f"127 drawn heard in cyan {cy(r['fx_labels'])}, the image without this none; every knob byte for byte the same",
      r["fx_ids"][:4] == [0x166, 0x167, 0x168, 0x169] and len(cy(r["fx_labels"])) == 1 and not cy(c["fx_labels"]) and
      r["fx_big"] == c["fx_big"], (cy(r["fx_labels"]), cy(c["fx_labels"])))

print(f"{'all passed' if not fails else f'{fails} FAILED'} ({time.time() - t0:.0f} s)")
sys.exit(1 if fails else 0)
