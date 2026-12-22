"""The pad editing screen and the Mixer show what a MIDI controller makes a pad play (src/ccvis.c, bank 2; its call in
wavetable_b2.c wt_poll_b2), under Unicorn on the built image, the whole firmware running (fwrig.Sim: boot, the GUI /
disk / audio tasks, MIDI bytes into the MIDI port's receive ring as the UART does; the DMA2D at register level).

A project with mod slots loads through the real loader: pad (0,0) has CC slots on every target ccvis.c follows (each its
own CC, channel 1, amounts of both signs); pad (0,1) listens on MIDI channel 2 (the app's set path) and has Mod Wheel,
MIDI Vol and MIDI Pan slots; pad (0,3) has none. Notes play on (0,0) and (0,1) so the engine runs their mod sums.
Checked:
 1. THE TABLE AGAINST THE ENGINE. Every engine mod sum (FUN_0806fb30's objects, found in memory by the source
    pointers in their slots) of every followed target: the CC copy its slot points at (0..1, or -1..1 for Filter and
    Pitch: the one ccvis.c reads), the pad engine object ccvis.c computes for Mod Wheel / MIDI Vol / MIDI Pan, the
    amount (x 2 for Pan and Grain Speed), the clamp, and its one other slot - the setting itself (/ 1000; Level as
    1 + dB / 64; none for Pitch). Stock's level gain (FUN_08060880) is 64 dB x (sum - 1). Then, for 7 sets of CC
    values (0 .. 127; the three controllers on channel 2), after notes start and stop: every sum the engine ran, its
    result in the setting's units (x 1000; Pitch the setting + 12000 x octaves; Level 64 dB x (sum - 1), silent at 0)
    equals ccvis.c's ccv_heard for the same store and setting, to the unit. (Grain Speed and Release run their sums only
    on a Granular pad / in a release: held by the structure above.)
 2. THE SCREEN. The Main page of (0,0) (screen 0x18) before any CC: pixel for pixel what the image draws with ccv_frame
    stubbed (the image without this). After CC74 = 127 (Filter), CC71 = 127 (Res) and CC20 = 100 on channel 2 (Pitch,
    -50 %) and one GUI frame: exactly those three value labels drawn with the heard values in cyan (palette 5), the
    others as stock; orange (palette 57, the settings' dots) on the screen; after the frame every knob holds byte for
    byte what the stubbed image's knobs hold (setting, turn state, texts, flags) but its vtable word; the pad's store
    unchanged; a quiet frame after wants no redraw. The Conf page of (0,1), scrolled to its Pan row, after MIDI Pan
    (CC10 = 0 on channel 2): the row drawn "-100.0%" in cyan.
 THE MIXER (screen 0x2e) after CC29 = 127 (Level of (0,0), -50 %) and MIDI Vol 127 / MIDI Pan 0 on channel 2: (0,0)'s
    and (0,1)'s Level texts heard in cyan, pixels differing only in their cells, every cell byte for byte the stubbed
    image's but the vtable word of the pads with MIDI slots on Level / Pan.
 3. A TURN. The Filter knob turned while CC74 = 127: the app stores what the stubbed image stores for the same turn
    (from the setting, not from the heard value: nothing jumps).
 4. CPU (GUI task; the audio task runs no code of ccvis.c - no instruction of it executes in any audio block): the
    instructions of ccvis.c per GUI frame on another screen, on the pad view with nothing moving, and on a frame after a
    CC moved (printed; held to small bounds).
 5. Bank 2 erased (BBEXTRA.BIN never written): the knobs keep stock's vtables and show the settings; no ccvis.c
    instruction runs.
"""
import re
import struct
import sys
import time

from unicorn import UC_HOOK_CODE

import fwrig

t0 = time.time()
APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
W, H = 320, 240
DMA2D = 0x52001000
RAM = 0x74000000
SURF, DC, BUF = RAM, RAM + 0x100, RAM + 0x1000
TAG_REF, TAG_MSG = 0x080EAF38, 0x080CFBA4
MIDI_MGR = 0x24002E88
PADVIEW_VT, BIG_VT, ROW_VT = 0x080F1284, 0x080F0144, 0x080F0C88
WAVS = {"Kick 808.wav": fwrig.wav16(4800, seed=1), "Snare_Tight.wav": fwrig.wav16(4800, seed=2),
        "HatOpen.wav": fwrig.wav16(4800, seed=3)}
PADS = {(0, 0): "Kick 808.wav", (0, 1): "Snare_Tight.wav", (0, 3): "HatOpen.wav"}
# (xml name, id, mode, cc, amount): every target ccvis.c follows, on pad (0,0), channel 1
TARGETS = [("res", 0x11, "whole", 71, 1000), ("dualfilcutoff", 0xC8, "whole", 74, 1000),
           ("panpos", 0x62, "whole", 22, -700), ("envattack", 0x3C, "whole", 23, 1000),
           ("envdecay", 0x3E, "whole", 24, 400), ("envrel", 0x40, "whole", 25, -1000),
           ("lforate", 0x09, "whole", 26, 1000), ("lfoamount", 0x0B, "whole", 27, -600),
           ("grainreadspeed", 0x5D, "whole", 28, 800), ("gaindb", 0x04, "level", 29, -500)]
PITCH = ("pitch", 0x5C, "pitch", 20, -500)      # channel 2 (src 0x8000 | 1 << 7 | 20)
SETTINGS = {0x11: 500, 0xC8: -300, 0x62: 200, 0x40: 600, 0x5C: 2000, 0x04: -6000, 0x5D: 1000, 0x0B: 300}
CTRL = [("gaindb", 0x04, "level", "midivol", 1000), ("panpos", 0x62, "whole", "midipan", 1000),
        ("res", 0x11, "whole", "modwheel", 800)]      # pad (0,1), MIDI In channel 2
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def slot(dest, src, amount, ch=0, cc=0):
    if src == "midicc":
        return f'<modsource dest="{dest}" src="midicc" mchan="{ch}" ccnum="{cc}" slot="0" amount="{amount}"/>'
    return f'<modsource dest="{dest}" src="{src}" slot="0" amount="{amount}"/>'


MODS = {(0, 0): [slot(n, "midicc", a, 0, cc) for n, _, _, cc, a in TARGETS] + [slot(PITCH[0], "midicc", PITCH[4], 1, PITCH[3])],
        (0, 1): [slot(n, s, a) for n, _, _, s, a in CTRL]}


class Unit:
    def __init__(self, b2live, clean=False):
        s = self.s = fwrig.Sim(fwrig.IMAGE, b2live, dict(WAVS))
        assert s.ok, s.b.crashes
        e, uc = self.e, self.uc = s.e, s.uc
        self.sym = e.sym
        if clean and "ccv_frame" in e.sym:
            e.stub(e.sym["ccv_frame"])      # the image without this: nothing installs ccvis.c's draws
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 3)
        uc.mem_map(RAM, 0x40000)
        ran, one, booted = s.save_project()
        assert ran and one, "savexml"
        s.settle(3)
        assert s.request_load(self.with_mods(booted))[0]
        for k in range(60):
            assert s.step(gui=k % 4 == 0), s.b.crashes
        self.gui = e.r32(0x24002E6C) & 0xFFFFFFFF
        for pid, v in SETTINGS.items():
            self.app_msg(0x6E, 0x00, pid, v)
        self.app_msg(0x6E, 0x01, 0x6A, 2)               # pad (0,1): MIDI In channel 2
        self.app_msg(0x6E, 0x01, 0xC8, -300)            # ... and its filter on (its Res sum runs)
        self.steps(3)

    @staticmethod
    def with_mods(booted):
        x = booted.decode("utf-8")
        for (r, c), f in PADS.items():
            m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>', x)
            x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\{f}" type="sample">\n'
                                      f'{m.group(1)}<params {m.group(2)}/>\n' +
                          "".join(f"{m.group(1)}{s}\n" for s in MODS.get((r, c), [])))
        return x.encode("utf-8")

    def store(self, r, c):
        self.uc.mem_write(SCRATCH + 0x300, struct.pack("<IHH", TAG_REF, r << 4 | c, 0))
        return self.s.call(0x08098D0C, APP, SCRATCH + 0x300)[1] & 0xFFFFFFFF

    def setting(self, st, pid):
        v = self.s.call(0x08093E9C, st, pid)[1] & 0xFFFFFFFF
        return v - (1 << 32) if v >> 31 else v

    def steps(self, n, gui=True):
        for _ in range(n):
            assert self.s.step(gui=gui), self.s.b.crashes

    def app_msg(self, kind, cell, a=0, b=0, c=0):
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", kind, 0, TAG_MSG, cell, 0, a, b, c))
        return self.s.call(0x080A1718, APP, SCRATCH + 0x7C0)

    def midi(self, *msgs):
        for data in msgs:
            head = self.e.r32(MIDI_MGR + 0x204) & 0xFFFFFFFF
            for k, byte in enumerate(data):
                self.uc.mem_write(MIDI_MGR + ((head + k) & 0x1FF), bytes([byte]))
            self.e.w32(MIDI_MGR + 0x204, head + len(data))

    def screen(self, r, c, n, frames=4):
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, r << 4 | c))
        self.uc.mem_write(APP + 0x28, struct.pack("<H", r << 4 | c))
        self.s.call(0x0809EAEC, APP, n, 0, 0)
        self.steps(frames)

    def view(self):
        return self.e.r32(self.gui + 0x2B4) & 0xFFFFFFFF

    def _dma2d_cr(self, uc, access, addr, size, value, _):
        cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
        if cr & 1:
            uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    def _dma2d(self, uc, access, addr, size, value, _):
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]  # noqa: E731
        if (value >> 16) & 7 != 3:
            uc.mem_write(DMA2D + 4, struct.pack("<I", 2))
            return
        nlr, omar, oor, opf, col = r(0x44), r(0x3C), r(0x40) & 0xFFFF, r(0x34) & 7, r(0x38)
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(opf, 1)
        for y in range(nl):
            uc.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def draw(self, full, partial):
        uc = self.uc
        uc.mem_write(SURF, struct.pack("<IHHBBH", BUF, W, H, 5, 1, 1))
        uc.mem_write(BUF, bytes(W * H))
        uc.mem_write(DC, struct.pack("<BBHII", full, partial, 0, SURF, 0))
        ok, _ = self.s.call(0x080AB5B8, self.gui + 0x280, DC)
        assert ok, self.s.b.crashes
        return bytes(uc.mem_read(BUF, W * H))

    def passes(self):
        return self.draw(1, 0), self.draw(0, 1)

    def labels_drawn(self, full, partial):
        """(text, colour) of every label the firmware's label draw puts down in one pass"""
        out = []

        def hook(uc, a, sz, _):
            lab = uc.reg_read(fwrig.UC_ARM_REG_R0)
            out.append((bytes(uc.mem_read(lab + 0x31, 0x20)).split(b"\0")[0].decode("latin-1"),
                        uc.mem_read(lab + 0x53, 1)[0]))
        hs = [self.uc.hook_add(UC_HOOK_CODE, hook, begin=a, end=a) for a in (0x080C3D2C, 0x080C3FC6)]   # whole, clipped
        self.draw(full, partial)
        for h in hs:
            self.uc.hook_del(h)
        return out


def cc(ch, num, val):
    return bytes([0xB0 | ch, num, val])


f32 = lambda u, a: struct.unpack("<f", bytes(u.mem_read(a, 4)))[0]  # noqa: E731

# ---------------------------------------------------------------- 1. the table against the engine
u = Unit(True)
e, uc, s = u.e, u.uc, u.s
st0, st1 = u.store(0, 0), u.store(0, 1)
NOTES = ((0, 0), (0, 1))
for p in NOTES:
    s.pad_msg(0x42, *p, 60, 127)
u.steps(4, gui=False)
midi_obj = e.r32(0x240445D0) & 0xFFFFFFFF
uni = [e.r32(midi_obj + 0x2B4 + 4 * ch) & 0xFFFFFFFF for ch in range(16)]
bi = [e.r32(midi_obj + 0x2F4 + 4 * ch) & 0xFFFFFFFF for ch in range(16)]
p0 = e.r32((e.r32(0x2400A9C0 + 0x10810) & 0xFFFFFFFF) + 8) & 0xFFFFFFFF
CTRL_PTR = {"modwheel": p0 + 4 * 0x1390 + 0x124, "midivol": p0 + 4 * 0x1390 + 0x12C, "midipan": p0 + 4 * 0x1390 + 0x134}
want = {}
for n, pid, mode, ccn, amt in TARGETS + [PITCH]:
    ch = 1 if n == "pitch" else 0
    want[uni[ch] + ccn * 8] = (pid, "uni", amt)
    want[bi[ch] + ccn * 8] = (pid, "bi", amt)
for n, pid, mode, src, amt in CTRL:
    want[CTRL_PTR[src]] = (pid, src, amt)


def mod_sums():
    """every engine mod sum holding one of our sources: (target id, source kind, amount float, clamp, result)"""
    import numpy as np
    found = {}
    for base, size in ((0x24000000, 0x80000), (0xC0000000, 0x800000)):
        m = np.frombuffer(bytes(uc.mem_read(base, size)), dtype="<u4")
        for k in np.nonzero(np.isin(m, np.array(list(want), dtype=np.uint32)))[0]:
            hit = base + 4 * int(k)
            for idx in range(4):
                o = hit - idx * 8
                cnt = e.r32(o + 0x24)
                if 0 < cnt <= 4 and idx in bytes(uc.mem_read(o + 0x20, cnt)):
                    pid, kind, amt = want[int(m[k])]
                    found.setdefault((pid, o), (kind, f32(uc, hit + 4), f32(uc, o + 0x28), f32(uc, o + 0x2C),
                                                f32(uc, o + 0x30), o))
                    break
    return found


BI = {0xC8, 0x5C}
FACTOR = {0x62: 2.0, 0x5D: 2.0}
CLAMP = {0x04: (0.0, 1.1875), 0x5C: (-4.0, 4.0), 0x62: (-1.0, 1.0), 0xC8: (-1.0, 1.0), 0x0B: (-1.0, 1.0), 0x5D: (0.0, 2.0)}
sums = mod_sums()
seen = {pid for pid, _ in sums}
check("the engine runs a mod sum with our source for every followed target (CC slots on (0,0), Mod Wheel / MIDI Vol / "
      "MIDI Pan on (0,1))", seen >= {t[1] for t in TARGETS} | {PITCH[1]}, sorted(hex(x) for x in seen))
bad = []
for (pid, o), (kind, amt_f, lo, hi, _, _) in sums.items():
    amt = next(t[-1] for t in TARGETS + [PITCH] + CTRL if t[1] == pid and (kind in ("uni", "bi")) == (t[3] not in CTRL_PTR))
    if kind in ("uni", "bi") and (kind == "bi") != (pid in BI):
        bad.append((hex(pid), "copy", kind))
    if abs(amt_f - amt / 1000 * FACTOR.get(pid, 1.0)) > 1e-6:
        bad.append((hex(pid), "amount", amt_f))
    if (lo, hi) != CLAMP.get(pid, (0.0, 1.0)):
        bad.append((hex(pid), "clamp", lo, hi))
base_bad = []
for (pid, o), (kind, amt_f, lo, hi, result, _) in sums.items():
    others = []
    for k in range(e.r32(o + 0x24)):
        idx = uc.mem_read(o + 0x20 + k, 1)[0]
        p = e.r32(o + idx * 8) & 0xFFFFFFFF
        if p not in want:
            others.append(f32(uc, o + idx * 8 + 4) * f32(uc, p + 4))
    sv = u.setting(st1 if kind in CTRL_PTR else st0, pid)
    base = [] if pid == 0x5C else [1 + sv / 64000] if pid == 0x04 else [sv / 1000]
    if len(others) != len(base) or any(abs(a - b) > 1e-4 for a, b in zip(others, base)):
        base_bad.append((hex(pid), kind, sv, others))
check("every one holds the setting itself as its one other slot (setting / 1000; Level 1 + dB / 64; Pitch none, its sum "
      "is the modulation alone): what ccvis.c's three kinds of sum assume", not base_bad, base_bad[:6])
check("every one: the CC copy ccvis.c reads (-1..1 only for Filter and Pitch), the amount x 1 (x 2 for Pan and Grain "
      "Speed), the clamp ccvis.c applies; Mod Wheel / MIDI Vol / MIDI Pan at the pad's engine object + 0x124 / 0x12c / "
      "0x134 (column order, 0x1390 apart, from engine + 0x10810 -> + 8)", not bad, bad[:6])

# Level: stock's gain for a sum m is 64 dB x (m - 1) (FUN_08060880, its table): s0 in at its entry, s0 out at the return
S0 = fwrig.arm_const.UC_ARM_REG_S0
fbits = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]  # noqa: E731
ratios, box = [], {}
h_in = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: uc_.reg_write(S0, fbits(box["m"])), begin=0x08060880, end=0x08060880)
h_out = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: a in (0x080608FC, 0x08060902, 0x0806090A, 0x08060912) and
                    box.__setitem__("g", uc_.reg_read(S0)), begin=0x080608FC, end=0x08060912)   # its four bx lr
for m in (0.25, 0.5, 0.75, 1.0, 1.1, 1.1875):
    box["m"] = m
    s.call(0x08060880, 0)
    ratios.append((m, struct.unpack("<f", struct.pack("<I", box["g"] & 0xFFFFFFFF))[0]))
uc.hook_del(h_in)
uc.hook_del(h_out)
g_one = dict(ratios)[1.0]
check("stock's level gain for a mod sum m is 64 dB x (m - 1) (FUN_08060880 at m = 0.25 .. 1.1875, within 0.05 dB)",
      all(abs(20 * __import__("math").log10(g / g_one) - 64 * (m - 1)) < 0.05 for m, g in ratios), ratios)


def expect(pid, mode, setting, result):
    if mode == "level":                 # the sum holds the setting as 1 + dB / 64: stock plays (sum - 1) x 64 dB
        return -96000 if result <= 0 else round(64000 * (result - 1.0))
    if mode == "pitch":
        return max(-24000, min(24000, setting + round(12000 * result)))
    lo, hi = {0x62: (-1000, 1000), 0xC8: (-1000, 1000), 0x5D: (0, 2000)}.get(pid, (0, 1000))
    return max(lo, min(hi, round(1000 * result)))


MODE = {t[1]: t[2] for t in TARGETS + [PITCH] + CTRL}
HEARD = e.sym.get("ccv_heard")
check("the image has ccvis.c (ccv_heard, ccv_frame)", HEARD and "ccv_frame" in e.sym)
STRUCT_ONLY = {0x5D, 0x40}      # Grain Speed (a Granular pad's grains) and Release (a release in progress) run their sums
                                # only then: held above by their slots (copy, amount, clamp, the setting as the base)
diffs, n_cmp, covered = [], 0, set()
for vals in ((0, 0), (1, 1), (37, 64), (64, 100), (100, 37), (127, 0), (127, 127)):
    msgs = [cc(0, t[3], vals[i % 2]) for i, t in enumerate(TARGETS)] + [cc(1, PITCH[3], vals[1])]
    msgs += [cc(1, 7, vals[0]), cc(1, 10, vals[1]), cc(1, 1, vals[0])]
    live = mod_sums()
    for (pid, o) in live:
        e.w32(o + 0x30, 0x7FC00001)                    # a NaN no sum produces: only sums the engine ran are compared
    u.midi(*msgs)
    u.steps(1, gui=False)
    for p in NOTES:                                     # notes again, then off: the sums a note start or a release runs
        s.pad_msg(0x42, *p, 60, 127)
    u.steps(2, gui=False)
    for p in NOTES:
        s.pad_msg(0x43, *p, 60, 0)
    u.steps(2, gui=False)
    for (pid, o), (kind, amt_f, lo, hi, result, _) in sorted(mod_sums().items()):
        if e.r32(o + 0x30) & 0xFFFFFFFF == 0x7FC00001:
            continue
        covered.add((pid, kind in CTRL_PTR))
        st, pad = (st1, 4) if kind in CTRL_PTR else (st0, 0)
        v = u.setting(st, pid)
        uc.mem_write(SCRATCH + 0x900, bytes(4))
        ok, has = s.call(e.sym["ccv_heard"], st, pad << 16 | pid, v & 0xFFFFFFFF, SCRATCH + 0x900) if HEARD else (1, 0)
        got = struct.unpack("<i", uc.mem_read(SCRATCH + 0x900, 4))[0]
        exp = expect(pid, MODE[pid], v, result)
        n_cmp += 1
        if not has or abs(got - exp) > 0:
            diffs.append((hex(pid), kind, vals, v, result, exp, got if has else None))
check(f"ccv_heard = the engine's own result in the setting's units, to the unit, over {n_cmp} sums (9 targets, CC "
      "slots on channels 1 and 2 and the three controllers, 7 sets of values, settings off their defaults)",
      not diffs and covered == {(t[1], False) for t in TARGETS + [PITCH] if t[1] not in STRUCT_ONLY} |
      {(t[1], True) for t in CTRL},
      (diffs[:5], sorted(covered)))
uc.mem_write(SCRATCH + 0x900, bytes(4))
ok, has = s.call(e.sym["ccv_heard"], u.store(0, 3), 12 << 16 | 0xC8, 0, SCRATCH + 0x900) if HEARD else (1, 1)
check("a pad with no MIDI slot: ccv_heard says so (nothing to follow)", not has)


def crafted(slots, pid, v, table=()):
    """ccv_heard on a store of our own (its slot list at + 0x10, the count at + 0x14), CC table entries written in
    place for the call ((ch, cc, bipolar copy, value)), then put back: the heard value, None if nothing drives it"""
    keep = []
    for ch, num, b, val in table:
        a = (bi if b else uni)[ch] + num * 8 + 4
        keep.append((a, bytes(uc.mem_read(a, 4))))
        uc.mem_write(a, struct.pack("<f", val))
    uc.mem_write(SCRATCH + 0xC40, b"".join(struct.pack("<iHHHH", amt, src, d, 0, 0) for amt, src, d in slots))
    uc.mem_write(SCRATCH + 0xC00, bytes(0x10) + struct.pack("<IH", SCRATCH + 0xC40, len(slots)) + bytes(10))
    uc.mem_write(SCRATCH + 0x900, bytes(4))
    _, got = s.call(HEARD, SCRATCH + 0xC00, pid, v & 0xFFFFFFFF, SCRATCH + 0x900) if HEARD else (1, 0)
    for a, b in keep:
        uc.mem_write(a, b)
    return struct.unpack("<i", uc.mem_read(SCRATCH + 0x900, 4))[0] if got else None


CCS = lambda ch, num: 0x8000 | ch << 7 | num  # noqa: E731
edge = {
    "Level -6 dB, -100 % x 1.0: silent (the engine's sum below 0), shown as the knob's bottom": (
        crafted([(-1000, CCS(0, 50), 0x04)], 0x04, -6000, [(0, 50, 0, 1.0)]), -96000),
    "Level +6 dB, +100 % x 1.0: the engine's sum stops at 1.1875 (+12 dB)": (
        crafted([(1000, CCS(0, 50), 0x04)], 0x04, 6000, [(0, 50, 0, 1.0)]), 12000),
    "a CC slot on CC 121 (the table holds CC 0..119; the engine never sees 120..127): not followed": (
        crafted([(1000, CCS(0, 121), 0xC8)], 0xC8, 0), None),
    "channel 16, CC 119 (the table's last entry): followed": (
        crafted([(1000, CCS(15, 119), 0x11)], 0x11, 0, [(15, 119, 0, 0.5)]), 500),
    "rounded to the nearest unit (Res 100 + 1.6 -> 102; Filter 0 - 1.6 on the -1..1 copy -> -2)": (
        (crafted([(1000, CCS(0, 51), 0x11)], 0x11, 100, [(0, 51, 0, 0.0016)]),
         crafted([(1000, CCS(0, 52), 0xC8)], 0xC8, 0, [(0, 52, 1, -0.0016)])), (102, -2)),
    "LFO 2 (source 5) and source 0x1b (between Mod Wheel and MIDI Vol) slots: not followed (only MIDI sources)": (
        crafted([(1000, 5, 0xC8), (1000, 0x1B, 0xC8)], 0xC8, 0), None),
}
bad_edge = {k: v for k, v in edge.items() if v[0] != v[1]}
check("ccv_heard at the edges: " + "; ".join(edge), not bad_edge, bad_edge)

# ---------------------------------------------------------------- 2. the screen (and 4. CPU)
def ccvis_range(e):
    """ccvis.o's code, from the link map"""
    m = re.search(r"\n \.text\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+) out/obj/ccvis\.o", open("out/cave.map").read())
    return (int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2), 16) - 1) if m else (1, 0)


def scenario(clean):
    """the Main page of (0,0), then CCs, then a quiet frame: knobs, store, labels drawn, pixels, ccvis instructions"""
    w = Unit(True, clean)
    lo, hi = ccvis_range(w.e)
    count = [0]
    w.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: count.__setitem__(0, count[0] + 1), begin=lo, end=hi)
    out = {}
    w.screen(0, 3, 0x2, 4)                                     # the Pads screen: another screen
    count[0] = 0
    w.steps(1)
    out["cpu_other"] = count[0]
    w.screen(0, 0, 0x18, 4)
    v = w.view()
    out["vt"] = w.e.r32(v) & 0xFFFFFFFF
    out["before"] = w.passes()
    count[0] = 0
    w.steps(1)
    out["cpu_idle"] = count[0]
    st = w.store(0, 0)
    store0 = bytes(w.uc.mem_read(w.e.r32(st + 4) & 0xFFFFFFFF, 8 * 110))
    w.midi(cc(0, 74, 127), cc(0, 71, 127), cc(1, 20, 100))
    count[0] = 0
    w.s.audio_block()
    out["cpu_audio"] = count[0]
    count[0] = 0
    low = [0xFFFFFFFF]
    hs = w.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: low.__setitem__(0, min(low[0], uc.reg_read(fwrig.UC_ARM_REG_SP))))
    big = [v + 0xA5E8 + 0x40 + i * 0x3D0 for i in range(8)]
    seen = []                                                  # the knobs' redraw flags when the frame's draw starts

    def at_draw(uc, a, sz, _):
        if not seen:
            dc = uc.reg_read(fwrig.UC_ARM_REG_R1)
            seen.append((bytes(uc.mem_read(dc, 2)), [(w.e.r8(k + 0x9D), w.e.r8(k + 0xA0 + 0x55) | w.e.r8(k + 0xA0 + 0x56))
                                                     for k in big]))
    hd = w.uc.hook_add(UC_HOOK_CODE, at_draw, begin=0x080AB5B8, end=0x080AB5B8)
    assert w.s.gui_frame()
    w.uc.hook_del(hs)
    w.uc.hook_del(hd)
    out["cc_frame_marks"] = seen[0] if seen else None
    out["gui_sp_low"] = low[0]
    out["cpu_change"] = count[0]
    out["labels"] = w.labels_drawn(0, 1) + w.labels_drawn(1, 0)
    out["after"] = w.passes()
    out["knobs"] = [bytes(w.uc.mem_read(k + 4, 0x3D0 - 4)) for k in big]
    out["knob_vt"] = [w.e.r32(k) & 0xFFFFFFFF for k in big]
    out["store_same"] = bytes(w.uc.mem_read(w.e.r32(st + 4) & 0xFFFFFFFF, 8 * 110)) == store0
    count[0] = 0
    w.steps(1)
    out["cpu_quiet"] = count[0]
    out["quiet_flags"] = [(w.e.r8(k + 0x9C), w.e.r8(k + 0x9D)) for k in big]
    # 3. a turn of the Filter knob (big knob 1 on this page): the view's encoder message, then the app's set path
    w.uc.mem_write(SCRATCH + 0xA00, struct.pack("<HHIHHHHhH", 0x32, 0, TAG_MSG, 0, 0, 1, 0, 200, 0) + bytes(12))
    w.s.call(0x080B91CC, v, SCRATCH + 0xA00)
    w.steps(3)
    out["turned"] = w.setting(st, 0xC8)
    # the Mixer: (0,0)'s Level by CC29 (-50 %, setting -6 dB), (0,1)'s by MIDI Vol and its Pan by MIDI Pan (channel 2)
    w.screen(0, 3, 0x2E, 4)
    mv = w.view()
    out["mx_vt"] = w.e.r32(mv) & 0xFFFFFFFF
    w.steps(1)
    count[0] = 0
    w.steps(1)
    out["cpu_mixer_idle"] = count[0]
    out["mx_before"] = w.passes()
    w.midi(cc(0, 29, 127), cc(1, 7, 127), cc(1, 10, 0))
    mxseen = []                                                # did a frame's draw start (and the two cells' flags then)

    def at_mx_draw(uc, a, sz, _):
        if not mxseen:
            mxseen.append([(w.e.r8(c + 0x17C), w.e.r8(c + 0x17D)) for c in (mv + 0x3AC, mv + 0x3AC + 0x1A0)])
    hd = w.uc.hook_add(UC_HOOK_CODE, at_mx_draw, begin=0x080AB5B8, end=0x080AB5B8)
    w.steps(2)
    w.uc.hook_del(hd)
    out["mx_marks"] = mxseen[0] if mxseen else None
    out["mx_labels"] = w.labels_drawn(1, 0) + w.labels_drawn(0, 1)
    out["mx_after"] = w.passes()
    cells = [mv + 0x3AC + r * 0x680 + c * 0x1A0 for r in range(4) for c in range(4)]
    pan = {}                                                   # each cell's pan state (+ 0x180 .. + 0x187) as drawn

    def at_draw(uc, a, sz, _):
        r0 = uc.reg_read(fwrig.UC_ARM_REG_R0)
        pan.setdefault(r0, bytes(uc.mem_read(r0 + 0x180, 8)))
    hk = w.uc.hook_add(UC_HOOK_CODE, at_draw, begin=0x080A43B8, end=0x080A43B8)   # the cell's draw, FUN_080a43b8
    w.draw(1, 0)
    w.uc.hook_del(hk)
    out["mx_pan"] = [pan.get(a) for a in cells]
    out["mx_cells"] = [bytes(w.uc.mem_read(a + 4, 0x1A0 - 4)) for a in cells]
    out["mx_cell_vt"] = [w.e.r32(a) & 0xFFFFFFFF for a in cells]
    # the Conf page of (0,1): its Pan row, MIDI Pan on channel 2
    w.screen(0, 1, 0x1C, 4)
    v = w.view()
    for _ in range(8):                                         # the row-select encoder down to the Pan row
        w.uc.mem_write(SCRATCH + 0xA00, struct.pack("<HHIHHHHhH", 0x32, 0, TAG_MSG, 1, 0, 0, 0, 400, 0) + bytes(12))
        w.s.call(0x080B91CC, v, SCRATCH + 0xA00)
        w.steps(1)
    w.midi(cc(1, 10, 0))
    w.steps(2)
    out["conf_labels"] = w.labels_drawn(1, 0) + w.labels_drawn(0, 1)
    rows = [v + 0xD50 + 0xE8 + i * 0x328 + 0x38 for i in range(min(w.e.r32(v + 0xD50 + 0x9868), 48))]
    out["conf_rows"] = [bytes(w.uc.mem_read(k + 4, 0x328 - 4)) for k in rows]
    out["conf_row_vt"] = [w.e.r32(k) & 0xFFFFFFFF for k in rows]
    out["conf_row_ids"] = [w.e.r32(k + 0x14) & 0xFFFFFFFF for k in rows]
    # back to (0,0)'s Main page through another screen, no controller moved meanwhile (CC74 still 127); the page's
    # knobs given stock's vtable back while away (as a rebuild of the view would): the first frame back starts afresh
    w.screen(0, 0, 0x18, 4)                                    # the page as ccv_frame last saw it
    w.screen(0, 3, 0x2, 4)
    for i in range(8):
        w.e.w32(v + 0xA5E8 + 0x40 + i * 0x3D0, BIG_VT)
    w.screen(0, 0, 0x18, 4)
    out["back_labels"] = w.labels_drawn(1, 0) + w.labels_drawn(0, 1)
    return out, w


real, wr = scenario(False)
clean, wc = scenario(True)
check("the pad editing view is up (its vtable) in both runs", real["vt"] == clean["vt"] == PADVIEW_VT)
check("before any CC: the Main page pixel for pixel the image without this (ccv_frame stubbed)",
      real["before"] == clean["before"])
lab = set(real["labels"])
check('after CC74 / CC71 = 127, CC20 = 100 (channel 2): Filter (-30.0 %), Res (50.0 %) and Pitch (+2.00) drawn with '
      'the heard values in cyan ("68.4%": +98.4 %, stock\'s CC 127 on the -1..1 copy; "100.0%"; "-1.37": -50 % of '
      '0.5626 octave), every other value as stock draws it',
      {("68.4%", 5), ("100.0%", 5), ("-1.37", 5)} <= lab and sum(c == 5 for t, c in lab) == 3, sorted(lab)[:24])
check("... the image without this draws the settings (-30.0%, 50.0%, +2.00) and no cyan value",
      {("-30.0%", 3), ("50.0%", 3), ("+2.00", 3)} <= set(clean["labels"]) and not any(c == 5 for t, c in clean["labels"]),
      sorted(set(clean["labels"]))[:24])
part_r, part_c = real["after"][1], clean["after"][1]
check("orange (palette 57: the settings' dots) is drawn after the CCs, and never by the image without this",
      57 in part_r and 57 not in part_c and 57 not in real["before"][1])
check("after the frame every knob holds byte for byte what the image without this holds (setting, turn state, texts, "
      "flags: the draw put back all it changed); only the vtable word differs, on the seven knobs a MIDI slot drives "
      "(all but Sustain)",
      real["knobs"] == clean["knobs"] and [a != b for a, b in zip(real["knob_vt"], clean["knob_vt"])] ==
      [True, True, True, True, True, True, False, True],
      [i for i, (a, b) in enumerate(zip(real["knobs"], clean["knobs"])) if a != b])
check("the pad's settings store is untouched by the CCs and the frames", real["store_same"] and clean["store_same"])
mk = real["cc_frame_marks"], clean["cc_frame_marks"]
check("the GUI frame after the CCs redraws: its draw (FUN_080ab5b8) runs with the Filter, Pitch and Res knobs' values "
      "marked (by ccv_frame); the image without this draws nothing in that frame (stock marks nothing on a CC)",
      mk[0] is not None and all(mk[0][1][i][1] == 1 for i in (1, 2, 3)) and
      (mk[1] is None or all(f == (0, 0) for f in mk[1][1])), mk)
check("a quiet frame after: no knob wants a redraw", all(f == (0, 0) for f in real["quiet_flags"]), real["quiet_flags"])
check(f"a turn of the Filter knob while CC74 = 127 stores what the image without this stores ({real['turned']} vs "
      f"{clean['turned']}: from the setting, -300 + the step)", real["turned"] == clean["turned"] != -300,
      (real["turned"], clean["turned"]))
cl = set(real["conf_labels"])
check('the Conf page of (0,1): MIDI Pan at CC10 = 0 (channel 2, amount 100 %) draws its Pan row heard, "-100.0%" in cyan',
      any(t.endswith("-100.0%") and c == 5 for t, c in cl), sorted(cl)[:20])
pan_row = [i for i, x in enumerate(real["conf_row_ids"]) if x == 0x62]
check("... after that frame every row of the Conf page holds byte for byte what the image without this holds (value, "
      "turn state, texts, colours: the row's draw put back all it changed), only the vtable word differs, on the Pan row",
      real["conf_rows"] == clean["conf_rows"] and real["conf_row_ids"] == clean["conf_row_ids"] and pan_row and
      [a != b for a, b in zip(real["conf_row_vt"], clean["conf_row_vt"])][pan_row[0]] and
      all(b == ROW_VT for b in clean["conf_row_vt"]),
      ([i for i, (a, b) in enumerate(zip(real["conf_rows"], clean["conf_rows"])) if a != b], pan_row,
       [hex(x) for x in real["conf_row_vt"]]))
check("back on (0,0)'s Main page through another screen, CC74 unchanged at 127: Filter still drawn heard, \"68.9%\" in "
      "cyan (the setting -29.5 % since the turn above, + 98.4 %), even with the knobs' vtables put back to stock's while "
      "away; the image without this draws \"-29.5%\"",
      ("68.9%", 5) in set(real["back_labels"]) and ("-29.5%", 3) in set(clean["back_labels"]),
      (sorted(set(real["back_labels"]))[:12], sorted(set(clean["back_labels"]))[:12]))
check("the Mixer is up (its vtable 0x080f0f10) in both runs; before the CCs pixel for pixel the image without this",
      real["mx_vt"] == clean["mx_vt"] == 0x080F0F10 and real["mx_before"] == clean["mx_before"])
ml = set(real["mx_labels"])
check('the Mixer after CC29 = 127 (channel 1) and MIDI Vol 127 / MIDI Pan 0 (channel 2): (0,0)\'s Level drawn "-37." '
      '(-6 dB - 50 % x 0.992 x 64 dB = -37.7 dB, cut to the cell\'s 4 characters as stock cuts it) and (0,1)\'s "+11." '
      '(MIDI Vol\'s curve at 127: +0.185 x 64 dB = +11.8 dB), both in cyan; the image without this draws "-6.0", "+0.0"',
      {("-37.", 5), ("+11.", 5)} <= ml and sum(c == 5 and t != "" for t, c in ml) == 2 and
      not any(c == 5 for t, c in clean["mx_labels"]) and ("-6.0", 3) in set(clean["mx_labels"]), sorted(ml)[:16])
dx = [i % W for a, b in zip(real["mx_after"], clean["mx_after"]) for i in range(W * H) if a[i] != b[i]]
check("... the pixels differ from the image without this only in the first two columns of cells (pads (0,0), (0,1): "
      "their Level texts and (0,1)'s Pan marker, now at the left end)", dx and min(dx) >= 32 and max(dx) < 160,
      (min(dx) if dx else None, max(dx) if dx else None))
check("... after the frame the 16 cells hold byte for byte what the image without this holds but the vtable word of the "
      "driven ones: all but (0,3)'s (every empty pad has stock's default MIDI Vol -> Level and MIDI Pan -> Pan slots; "
      "(0,3)'s sample came in without slots)", real["mx_cells"] == clean["mx_cells"] and
      [a != b for a, b in zip(real["mx_cell_vt"], clean["mx_cell_vt"])] == [i != 3 for i in range(16)],
      ([i for i, (a, b) in enumerate(zip(real["mx_cells"], clean["mx_cells"])) if a != b],
       [hex(a) for a in real["mx_cell_vt"]][:4], [hex(a) for a in clean["mx_cell_vt"]][:4]))
check("the Mixer's frames after those CCs redraw (ccv_frame marks the driven cells: their draw runs); the image without "
      "this draws nothing then", real["mx_marks"] is not None and clean["mx_marks"] is None,
      (real["mx_marks"], clean["mx_marks"]))
check("... drawn: (0,1)'s Pan marker at MIDI Pan's value (its cell's pan state differs from the image without this), "
      "every other cell's as the image without this draws it", None not in real["mx_pan"] and
      [a != b for a, b in zip(real["mx_pan"], clean["mx_pan"])] == [i == 1 for i in range(16)],
      ([a.hex() if a else a for a in real["mx_pan"][:3]], [a.hex() if a else a for a in clean["mx_pan"][:3]]))
check(f"the frame that draws the heard values goes {clean['gui_sp_low'] - real['gui_sp_low']} bytes deeper into the GUI "
      "task's stack (8 KB, the thread table's 0x800 words) than the same frame without this: at most 512",
      0 <= clean["gui_sp_low"] - real["gui_sp_low"] <= 512, (hex(real["gui_sp_low"]), hex(clean["gui_sp_low"])))
check("no ccvis.c instruction runs in an audio block", real["cpu_audio"] == 0, real["cpu_audio"])
print(f"     CPU, ccvis.c instructions per GUI frame: another screen {real['cpu_other']}, Mixer nothing moving "
      f"{real['cpu_mixer_idle']}, pad view nothing moving "
      f"{real['cpu_idle']}, quiet frame after {real['cpu_quiet']}, the frame after a CC moved {real['cpu_change']} "
      f"(installs, marks, and the draws' substitution; the frame's redraw itself is stock's)")
check("CPU: at most 40 instructions a frame on another screen; on the pad view with nothing moving at most 100 + 50 a "
      "MIDI slot (this pad has 11); on the Mixer at most 2,600 (16 pads, 15 of them with 2 or more MIDI slots)",
      real["cpu_other"] <= 40 and real["cpu_idle"] <= 650 and real["cpu_quiet"] <= 650 and real["cpu_mixer_idle"] <= 2600,
      (real["cpu_other"], real["cpu_idle"], real["cpu_quiet"]))

# ---------------------------------------------------------------- 5. bank 2 erased
n = Unit(False)
lo, hi = ccvis_range(n.e)
cnt = [0]
n.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: cnt.__setitem__(0, cnt[0] + 1), begin=lo, end=hi)
n.screen(0, 0, 0x18, 4)
v = n.view()
n.midi(cc(0, 74, 127), cc(0, 71, 127))
n.steps(2)
labs = n.labels_drawn(0, 1) + n.labels_drawn(1, 0)
vts = [n.e.r32(v + 0xA5E8 + 0x40 + i * 0x3D0) & 0xFFFFFFFF for i in range(8)]
check("bank 2 erased: the knobs keep stock's vtable, show the settings (no cyan value), no ccvis.c instruction runs",
      all(x == BIG_VT for x in vts) and not any(c == 5 and t in ("98.4%", "100.0%") for t, c in labs) and cnt[0] == 0,
      (vts, cnt[0]))

# ---------------------------------------------------------------- 6. the Pos page, the Waveform screen, FX cells
POS = [("samstart", 0x8F, 40, 700, -1), ("samlen", 0x90, 41, -600, 0), ("loopstart", 0x91, 42, 500, -1),
       ("loopend", 0x92, 43, -800, -1)]
POS_SUM = {0x8F: 0x1B8, 0x90: 0x1EC, 0x91: 0x220, 0x92: 0x254}     # a voice's sums (FUN_08056f0c / 08056e84 ...)
FXS = [(0, "feedback", 0x38, 51, 300), (0, "cutoff", 0x0E, 52, -100), (0, "delay", 0x32, 50, 600),
       (1, "decay", 0x37, 53, 400), (1, "predelay", 0x3B, 54, 500)]
MODS = {(0, 0): [slot(n, "midicc", a, 0, c) for n, _, c, a, _ in POS]}
_wm5 = Unit.with_mods


def _wm6(booted):
    x = _wm5(booted).decode()
    for r in (0, 1):
        m = re.search(rf'<cell row="{r}" layer="3" type="[a-z]+">\n( *)<params [^\n]*/>\n', x)
        x = x.replace(m.group(0), m.group(0) + "".join(m.group(1) + slot(d, "midicc", a, 0, c) + "\n"
                                                       for rr, d, _, c, a in FXS if rr == r))
    return x.encode()


Unit.with_mods = staticmethod(_wm6)
CCS6 = [cc(0, 40, 64), cc(0, 41, 127), cc(0, 42, 100), cc(0, 43, 127), cc(0, 51, 127), cc(0, 52, 127), cc(0, 53, 90),
        cc(0, 54, 127)]


def knobs_of(w, at):
    return [bytes(w.uc.mem_read(k + 4, 0x2E0 - 4)) for k in at], [w.e.r32(k) & 0xFFFFFFFF for k in at]


def scenario6(clean):
    w = Unit(True, clean)
    lo, hi = ccvis_range(w.e)
    count = [0]
    w.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: count.__setitem__(0, count[0] + 1), begin=lo, end=hi)
    out = {}
    for n in (0x19, 0x1A, 0x1B, 0x1D):                       # the pad view's Pos page: the one with a Start row
        w.screen(0, 0, n, 4)
        v = w.view()
        rows = [v + 0xD50 + 0xE8 + i * 0x328 + 0x38 for i in range(min(w.e.r32(v + 0xD50 + 0x9868), 48))]
        if any(w.e.r32(k + 0x14) == 0x8F for k in rows):
            break
    out["pos_page"] = n
    out["pos_before"] = w.labels_drawn(1, 0)
    w.midi(*CCS6)
    s_ = w.s
    s_.pad_msg(0x42, 0, 0, 60, 127)                          # a note: the engine runs the pad's Pos sums
    w.steps(3)
    out["pos_labels"] = w.labels_drawn(1, 0) + w.labels_drawn(0, 1)
    out["pos_rows"] = [bytes(w.uc.mem_read(k + 4, 0x328 - 4)) for k in rows]
    out["pos_ids"] = [w.e.r32(k + 0x14) for k in rows]
    out["pos_vt"] = [w.e.r32(k) & 0xFFFFFFFF for k in rows]
    count[0] = 0
    w.steps(1)
    out["cpu_pos_idle"] = count[0]
    midi_obj = w.e.r32(0x240445D0) & 0xFFFFFFFF
    uni = w.e.r32(midi_obj + 0x2B4) & 0xFFFFFFFF
    import numpy as np                                       # the playing voice: its Start sum points at CC40's entry
    m = np.frombuffer(bytes(w.uc.mem_read(0x24000000, 0x80000)), dtype="<u4")
    p0_ = 0
    for k in np.nonzero(m == uni + 8 * 40)[0]:
        for j in range(4):
            o = 0x24000000 + 4 * int(k) - 8 * j
            if (f32(w.uc, o + 0x28), f32(w.uc, o + 0x2C)) == (-1.0, 1.0):
                p0_ = o - 0x1B8
    out["frames"] = w.s.call(0x080636F0, w.e.r32(p0_ + 0xC) & 0xFFFFFFFF)[1] if p0_ else 0
    out["pos_hi"] = {w.e.r32(k + 0x14): w.e.r32(k + 0x150) for k in rows}
    st = w.store(0, 0)
    out["pos_sums"] = {pid: (f32(w.uc, p0_ + o + 0x30), f32(w.uc, p0_ + o + 0x28), f32(w.uc, p0_ + o + 0x2C),
                             any(w.e.r32(p0_ + o + 8 * k) & 0xFFFFFFFF == uni + 8 * c for k in range(4)),
                             w.setting(st, pid)) for n_, pid, c, _, _ in POS for o in (POS_SUM[pid],)}
    if not clean:
        h = w.e.sym["ccv_heard"]
        out["pos_heard"] = {}
        for pid in POS_SUM:
            w.uc.mem_write(SCRATCH + 0x7F0, struct.pack("<i", out["frames"]))     # frames in, heard out
            r_ = w.s.call(h, st, pid, out["pos_sums"][pid][4], SCRATCH + 0x7F0)[1]
            out["pos_heard"][pid] = (r_, struct.unpack("<i", w.uc.mem_read(SCRATCH + 0x7F0, 4))[0])
    # the Waveform screen (set_screen 6, view vtable 0x080f0004): Start / Length / Loop Start / Loop End
    w.screen(0, 0, 0x06, 4)
    v = w.view()
    out["wv_vt"] = w.e.r32(v) & 0xFFFFFFFF
    at = [v + 0x670 + i * 0x2E0 for i in range(4)]
    out["wv_ids"] = [w.e.r32(k + 0x14) for k in at]
    out["wv_labels"] = w.labels_drawn(1, 0) + w.labels_drawn(0, 1)
    out["wv_knobs"], out["wv_kvt"] = knobs_of(w, at)
    count[0] = 0
    w.steps(1)
    out["cpu_wv_idle"] = count[0]
    # the Delay cell's knob page (ref 0x300, set_screen 0x23) and the Reverb's (0x310)
    for ref, key in ((0x300, "dl"), (0x310, "rv")):
        w.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, ref))
        w.uc.mem_write(APP + 0x28, struct.pack("<H", ref))
        w.s.call(0x0809EAEC, APP, 0x23, 0, 0)
        w.steps(4)
        v = w.view()
        big = [v + 0x490 + i * 0x3D0 for i in range(8)]
        out[key + "_vt"] = w.e.r32(v) & 0xFFFFFFFF
        out[key + "_ids"] = [(w.e.r32(k + 0x94) & 0xFFFF, w.e.r32(k + 0x98)) for k in big]
        out[key + "_labels"] = w.labels_drawn(1, 0) + w.labels_drawn(0, 1)
        out[key + "_big"] = [bytes(w.uc.mem_read(k + 4, 0x3D0 - 4)) for k in big]
        out[key + "_bvt"] = [w.e.r32(k) & 0xFFFFFFFF for k in big]
        fst = APP + 0x2FC0 + (ref >> 4 & 0xF) * 0x18
        out[key + "_heard"] = {}
        if not clean:
            for _, d, pid, c, a in [f for f in FXS if f[0] == ref >> 4 & 0xF]:
                sv = w.setting(fst, pid)
                w.uc.mem_write(SCRATCH + 0x7F0, bytes(4))
                r_ = w.s.call(w.e.sym["ccv_heard"], fst, 0xFF << 16 | pid, sv, SCRATCH + 0x7F0)[1]
                out[key + "_heard"][pid] = (sv, r_, struct.unpack("<i", w.uc.mem_read(SCRATCH + 0x7F0, 4))[0])
        count[0] = 0
        w.steps(1)
        out["cpu_" + key + "_idle"] = count[0]
    return out


r6, c6 = scenario6(False), scenario6(True)
fr = r6["frames"]
ok, bad = True, []
for pid, (res, lo_, hi_, ptr, sv) in r6["pos_sums"].items():
    hi_c = {0x90: 0}.get(pid, -1)
    want = max(0, min(sv + int(fr * res), fr + hi_c))
    got = r6["pos_heard"][pid]
    if not (ptr and (lo_, hi_) == (-1.0, 1.0) and res != 0.0 and got[0] and abs(got[1] - want) <= 1):
        ok = False
        bad.append((hex(pid), res, lo_, hi_, ptr, sv, want, got))
check(f"THE POS PAGE'S TARGETS AGAINST THE ENGINE: Start / Length / Loop Start / Loop End's sums (the pad object's + "
      f"0x1b8 / 0x1ec / 0x220 / 0x254) read their CC's 0..1 copy, hold the modulation alone, clamp -1..1; ccv_heard = "
      f"setting + (int)(frames x sum) clamped as the engine plays it ({fr} frames; the rows' range tops "
      f"{ {hex(a): b for a, b in r6['pos_hi'].items() if a in POS_SUM} }, which ccvis.c takes for the frames)",
      ok and fr > 0 and all(r6["pos_hi"].get(p) == fr for p in POS_SUM), bad)
cy = lambda labs: sorted({t for t, c in labs if c == 5})  # noqa: E731
check(f"the Pos page (screen {r6['pos_page']:#x}) before the CCs: no value in cyan in either image",
      not cy(r6["pos_before"]) and not cy(c6["pos_before"]))
check(f"the Pos page after the CCs: rows drawn heard in cyan {cy(r6['pos_labels'])} (Start 0 + 4800 x 0.7 x 64 / 128 "
      f"= 1680, Length 4800 - 4800 x 0.6 x 127 / 128 = 1943); the image without this none",
      {"1680", "1943"} <= set(cy(r6["pos_labels"])) and not cy(c6["pos_labels"]),
      (cy(r6["pos_labels"]), cy(c6["pos_labels"])))
pos_drv = [i for i, x in enumerate(r6["pos_ids"]) if x in POS_SUM]
check("... after the frame every Pos row holds byte for byte what the image without this holds; only the vtable word of "
      "the four driven rows differs", r6["pos_rows"] == c6["pos_rows"] and len(pos_drv) == 4 and
      [i for i, (a, b) in enumerate(zip(r6["pos_vt"], c6["pos_vt"])) if a != b] == pos_drv,
      ([i for i, (a, b) in enumerate(zip(r6["pos_rows"], c6["pos_rows"])) if a != b], pos_drv))
check(f"the Waveform screen (view 0x080f0004, knobs {[hex(x) for x in r6['wv_ids']]}): its knobs' lines drawn heard "
      f"in cyan inside wavelabel.c's black edge {cy(r6['wv_labels'])}, the image without this none; after the frame the knobs byte for byte the same but "
      f"their vtable word", r6["wv_vt"] == 0x080F0004 and r6["wv_ids"] == [0x8F, 0x91, 0x90, 0x92] and
      {"Str: 1680", "Len: 1943"} <= set(cy(r6["wv_labels"])) and not cy(c6["wv_labels"]) and
      r6["wv_knobs"] == c6["wv_knobs"] and
      all(a != b for a, b in zip(r6["wv_kvt"], c6["wv_kvt"])), (cy(r6["wv_labels"]), r6["wv_ids"]))
fx_ok = []
for key in ("dl", "rv"):
    for pid, (sv, r_, h) in r6[key + "_heard"].items():
        a = next(f[4] for f in FXS if f[2] == pid)
        c = next(f[3] for f in FXS if f[2] == pid)
        val = {51: 127, 52: 127, 53: 90, 54: 127}.get(c)
        want = None if val is None else max(0, min(1000, round(sv + a * val * 128 / 16383)))
        fx_ok.append((key, hex(pid), sv, r_, h, want))
check(f"FX cells: ccv_heard for the Delay's / Reverb's CC slots = clamp(setting + amount x cc, 0 .. 1000) {fx_ok}",
      all(r_ and (w_ is None or abs(h - w_) <= 1) for _, _, _, r_, h, w_ in fx_ok) and len(fx_ok) == 5)
was = set()                                                  # the Delay and Reverb pages are one view: a knob keeps
for key, name in (("dl", "Delay"), ("rv", "Reverb")):        # the vtable it got on the Delay page
    drv = [i for i, (pid, _) in enumerate(r6[key + "_ids"]) if pid in {f[2] for f in FXS if f[3] in (51, 52, 53, 54)}]
    vtd = {i for i, (a, b) in enumerate(zip(r6[key + "_bvt"], c6[key + "_bvt"])) if a != b}
    check(f"the {name} cell's knob page (view 0x080f07bc, knobs {[hex(p) for p, _ in r6[key + '_ids']]}): the driven "
          f"knobs drawn heard in cyan {cy(r6[key + '_labels'])}, the image without this none; after the frame every knob "
          f"byte for byte the same, only the driven ones' vtable word differs",
          r6[key + "_vt"] == 0x080F07BC and drv and len(cy(r6[key + "_labels"])) >= len(drv) and
          not cy(c6[key + "_labels"]) and r6[key + "_big"] == c6[key + "_big"] and
          set(drv) <= vtd <= set(drv) | was,
          (drv, vtd, cy(r6[key + "_labels"]), [i for i, (a, b) in enumerate(zip(r6[key + "_big"], c6[key + "_big"])) if a != b]))
    was |= set(drv)
print(f"CPU, ccvis.c instructions per quiet GUI frame: Pos page {r6['cpu_pos_idle']}, Waveform {r6['cpu_wv_idle']}, "
      f"Delay page {r6['cpu_dl_idle']}, Reverb page {r6['cpu_rv_idle']}")
check("CPU: a quiet frame on these screens stays small (< 1500 instructions; the Waveform screen, which redraws its "
      "knobs every frame, < 6000: four knobs' value substitution)",
      max(r6["cpu_pos_idle"], r6["cpu_dl_idle"], r6["cpu_rv_idle"]) < 1500 and r6["cpu_wv_idle"] < 6000)

print(f"{'all passed' if not fails else f'{fails} FAILED'} ({time.time() - t0:.0f} s)")
sys.exit(1 if fails else 0)
