"""Leaving and entering the Oscillator and Wavetable pad modes on the BOOTED image, through stock's own paths (chopmode.c
chop_set, src/chop/chopmode_b2.c chop_mode_b2 / chop_sel_b2, src/clips/clipsel.c sel_assign_clear), under Unicorn.

The image is booted as test_bootmem.py boots it (its Boot class, the definitions above its boots), then driven as the
unit's GUI drives it: app message 0x6e through the app's handler FUN_080a1718 (chop_set, stock's set handler
FUN_0809fa50 behind it), the real loader FUN_08096ad8 + FUN_08090c9c + FinalizeBankLoading FUN_0809cb4c, savexml as the
disk task calls it, stock's recording-done handler FUN_0809d418 (engine message 0x26), stock's voice start FUN_08058548
for a note (which source it gets: stock's lookup FUN_08055054, or the Wavetable / Oscillator fake source) and stock's end
point FUN_08056e84 for the Start / Length the engine was last sent (case 0x8f / 0x90 of the engine pad's set-param,
FUN_080596b0: +0xf8 / +0x104, a non-zero Length clearing +0x5c0). Recorded: every engine set-param post FUN_0804c59c,
the engine pad reset FUN_0804c664, the sample loads FUN_0804c310, the mode resets FUN_0809aa94.
A pad's WAV is modelled as stock's fresh-header block leaves it (cell + 0x20 = its frames, then the reset by mode and the
re-send FUN_08099200); the engine does not run (no audio task): what it is sent is what is checked.

Checked, for the Oscillator and the Wavetable both:
  GAP3-1  Sample -> either -> Sample on a pad with a WAV (the user's Start / Length / loop / reverse / Launch / fade):
          the last step is stock's own mode change into Sample (a reset by mode from the mode-change site, the pad reset
          FUN_0804c664, the store re-sent: the same posts, in the same order, as the last step of stock's Sample ->
          Clip -> Sample on the same pad), so Start 0, Length and the loop end at the file's 96,000 frames, loop off,
          Launch Trigger, as stock's round trip leaves them; the engine's end point is the file's end, and a note gets
          stock's source. The values that differ from stock's round trip: Reverse and Loop Fade (entering either turns
          them off: the engines do not play with them; stock's reset never touches them), 0x8d (Clip's own reset
          leaves it at 1 in stock's round trip) and the starting values of a pad's first time as either mode, each
          sent to the engine pad by stock's set: Poly Mode Poly 4 (0xa0, both), Attack 800 ms (0x3c, Wavetable; its
          Detune 12 too), kept when it goes back to Sample
  GAP3-2  a Multisample pad (three zones) made either: its zones dissolved as by stock's own mode change out of
          Multisample (Clip): zone 0's file the pad's, the zones gone, no asset cell saved, a reload loads only that file
  GAP3-3  a recording finished onto an empty pad of either mode, Rec Quant None / 1 bar / 1 bar with the threshold on:
          the take plays (a note gets stock's source), the pad neither mode, stock's own choice of Sample / Clip kept,
          and the Shape / table kept for the way back
  GAP3-5  either mode left (Sample, Clip, ChopShop, Granular, New Rec, New Multi, the other one) and picked again:
          its table / Shape as it was, on an empty pad and on one with a WAV, and across a Save and a load
NOT run: the engine's own message handling (its pump), the GUI's views, a unit.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import struct
import time

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

_src = open("tests/whole/test_bootmem.py").read()
_g = {"__name__": "bootmem_defs", "__file__": __file__}
exec(compile(_src[:re.search(r"^# -+ the boots", _src, re.M).start()], "tests/whole/test_bootmem.py", "exec"), _g)
Boot, IMAGE, RET = _g["Boot"], _g["IMAGE"], _g["RET"]
GUI_TASK, DISK_TASK, DISK_OBJ, LOADER = _g["GUI_TASK"], _g["DISK_TASK"], _g["DISK_OBJ"], _g["LOADER"]
SCRATCH, PRESET = _g["SCRATCH"], _g["PRESET"]

APP = 0x24020088
APP_PADS = APP + 0x1840
MSGBUF = SCRATCH + 0x400
TMP = 0x71000000                               # scratch for a voice probe (not memory on the unit)
P_MODE, P_WT, P_OSC, P_WIDTH, P_MULTISAM = 0x8B, 0x18B, 0x13D, 0x13E, 0xEA
POS_OSC, POS_WT = 7, 8
J3 = {0x181, 0x185, 0x187, 0x18A, 0x18B, 0x192, 0x193, 0x163, 0x165, 0x13D, 0x13E, 0x13F, 0x140, 0x141, 0x142, 0x164}
FRAMES = 96000
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


class Rig:
    def __init__(self):
        b = self.b = Boot(IMAGE)
        self.pad_ctors = []
        b.uc.hook_add(UC_HOOK_CODE, lambda *_: self.pad_ctors.append(b.e.arg(0) & 0xFFFFFFFF), begin=0x08055450, end=0x08055450)
        self.ok = b.boot()
        e = self.e = b.e
        self.uc = e.uc
        self.gui_sp, self.disk_sp = b.task_stack(GUI_TASK), b.task_stack(DISK_TASK)

        def os_delay():                          # an engine queue found full: emptied, as the audio task would
            q = e.r32(0x2400A9C0 + 0x9A74) & 0xFFFFFFFF
            if q:
                e.w32(q + 0xDDE0, e.r32(q + 0xDDE4))
                e.w32(q + 0xE9E8, e.r32(q + 0xE9EC))
            e.ret(0)
        e.stubs[0x08077958] = os_delay
        self.posts, self.lookups, self.loads, self.resets = [], [], [], []
        u = self.uc
        u.hook_add(UC_HOOK_CODE, lambda *_: self.posts.append(("p", e.arg(1) & 0xFFFFFFFF, e.arg(2) & 0xFFFF, e.arg(3) & 0xFFFFFFFF)),
                   begin=0x0804C59C, end=0x0804C59C)
        u.hook_add(UC_HOOK_CODE, lambda *_: self.posts.append(("reset", e.arg(1) & 0xFFFFFFFF, 0, e.arg(2) & 0xFFFFFFFF)),
                   begin=0x0804C664, end=0x0804C664)
        u.hook_add(UC_HOOK_CODE, lambda *_: self.lookups.append(e.arg(1) & 0xFFFFFFFF), begin=0x08055054, end=0x08055054)
        u.hook_add(UC_HOOK_CODE, lambda *_: self.loads.append((e.arg(1) & 0xFFFFFFFF, self.cstr(e.arg(2)))),
                   begin=0x0804C310, end=0x0804C310)
        sel_reset = e.sym["sel_reset_cell"] & ~1
        u.hook_add(UC_HOOK_CODE, lambda *_: self.resets.append(u.reg_read(UC_ARM_REG_LR) & ~1), begin=sel_reset, end=sel_reset)
        u.mem_map(TMP, 0x20000)

    def cstr(self, a):
        return bytes(self.uc.mem_read(a & 0xFFFFFFFF, 96)).split(b"\0")[0].decode("latin1")

    def call(self, fn, *args, stack=(), sp=None, count=3_000_000_000):
        e, uc = self.e, self.uc
        addr = e.sym[fn] if isinstance(fn, str) else fn
        sp = (sp or self.gui_sp) - 0x40
        for i, v in enumerate(stack):
            e.w32(sp + 4 * i, v)
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        n = len(self.b.crashes)
        uc.emu_start(addr | 1, RET, count=count)
        if uc.reg_read(UC_ARM_REG_PC) != RET or len(self.b.crashes) != n:
            raise RuntimeError(f"{fn if isinstance(fn, str) else hex(fn)} stopped at {uc.reg_read(UC_ARM_REG_PC):#x} {self.b.crashes[n:]}")
        return uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF

    @staticmethod
    def pad(row, col):
        return APP_PADS + row * 0xF0 + col * 0x30

    def store(self, st):
        ent, n = self.e.r32(st + 4) & 0xFFFFFFFF, self.e.r16(st + 0xA)
        raw = bytes(self.uc.mem_read(ent, 8 * n)) if ent and n else b""
        return [struct.unpack_from("<Hxxi", raw, 8 * i) for i in range(n)]

    def get(self, st, pid):
        return dict(self.store(st)).get(pid)

    def fname(self, st):
        p = self.call(0x080460BA, st + 0x18)
        return self.cstr(p) if p else ""

    def ref(self, cell, at=MSGBUF + 0x40):
        self.uc.mem_write(at, struct.pack("<IHH", 0x080EAF38, cell, 0))
        return at

    def msg(self, mtype, cell, a=0, b=0, c=0):
        self.uc.mem_write(MSGBUF, struct.pack("<HHIHHiiI", mtype, 0, 0x080CFBA4, cell, 0, a, b, c))
        return self.call(0x080A1718, APP, MSGBUF)

    def set(self, cell, pid, value):              # app message 0x6e, as the pad view's rows and the Mode popup post it
        return self.msg(0x6E, cell, pid, value)

    def disk_args(self):
        return [self.e.r32(DISK_OBJ + o) & 0xFFFFFFFF for o in (0x2B0, 0x2B4, 0x2BC, 0x2C0)]

    def path(self):
        self.uc.mem_write(SCRATCH + 0x100, PRESET + b"\0")
        return SCRATCH + 0x100

    def save(self):
        a1, a2, a3, a4 = self.disk_args()
        self.call(0x08090704, a4, APP_PADS)
        self.b.written = []
        assert self.call("savexml", self.path(), a1, a2, a4, stack=(0xFFFFFFFF,), sp=self.disk_sp) == 1
        return b"".join(self.b.written)

    def load(self, xml):
        a1, a2, a3, a4 = self.disk_args()
        self.b.file = xml
        assert self.call(LOADER, self.path(), a1, a2, a3, sp=self.disk_sp) == 1
        self.call(0x08090C9C, DISK_OBJ, APP_PADS)
        self.call(0x0809CB4C, APP)

    def engine_pad(self, row, col):
        for p in self.pad_ctors:
            if self.e.r32(p + 0x18) & 0xFFFFFFFF == (row << 8 | col):
                return p

    def source(self, row, col, note=60):
        """a note on the pad (stock's voice start, class A as the engine's set-param gives a Sample pad): 'stock' = stock's
        sample lookup for this pad, 'fake' = the Wavetable / Oscillator fake source. A probe: memory put back after."""
        e, uc = self.e, self.uc
        pad = self.engine_pad(row, col)
        keep = [(a, bytes(uc.mem_read(a, n))) for a, n in ((0x24000000, 0x80000), (0xC0200000, 0x400000))]
        self.lookups.clear()
        try:
            uc.mem_write(TMP, bytes(0x10000))
            uc.mem_write(pad + 0x29, b"\x01")
            n0 = e.r32(pad + 0x6C)
            self.call(0x08058548, pad, TMP, 0, note, stack=(100, TMP + 0x8000, 1))
            n = e.r32(pad + 0x6C)
            v = e.r32(pad + 0x2C + 4 * (n - 1)) & 0xFFFFFFFF if n > n0 else 0
            src = e.r32(v + 0xC) & 0xFFFFFFFF if v else 0
            stream = e.r32(src + 0x20) & 0xFFFFFFFF if src else 0
            looked = list(self.lookups)
        finally:
            for a, d in keep:
                uc.mem_write(a, d)
        if stream == e.sym["wt_stream"] and not looked:
            return "fake"
        return "stock" if looked[:1] == [row << 8 | col] else f"other {looked}"

    def end_point(self, row, col, start, length):
        """stock's end point FUN_08056e84 for a voice of this pad playing a FRAMES-frame sample, the engine pad given
        Start / Length as its set-param stores them (+0xf8, +0x104; a non-zero Length clears +0x5c0)"""
        e, uc = self.e, self.uc
        pad = self.engine_pad(row, col)
        keep = bytes(uc.mem_read(pad, 0x1390))
        src, voice = TMP + 0x10000, TMP + 0x11000
        uc.mem_write(src, bytes(0x40))
        e.w32(src, 0x080D0880)
        e.w32(src + 0x10, FRAMES)
        uc.mem_write(voice, bytes(0x540))
        e.w32(voice + 0xC, src)
        e.w32(pad + 0xF8, start)
        e.w32(pad + 0x104, length)
        uc.mem_write(pad + 0x5C0, b"\0")
        uc.mem_write(pad + 0x574, b"\0")
        end = self.call(0x08056E84, pad, voice)
        uc.mem_write(pad, keep)
        return end


t0 = time.time()
r = Rig()
e, uc = r.e, r.uc
check(f"the image boots ({time.time() - t0:.0f} s), bank 2 live", r.ok and r.call("b2_live") == 1)

# ------------------------------------------------------------------- the project: three WAVs and a Multisample pad
xml0 = r.save().decode("latin1")
WAV = {(0, 0): "\\\\Kit\\\\bass.wav", (2, 1): "\\\\Kit\\\\snare.wav", (3, 2): "\\\\Kit\\\\hat.wav", (3, 0): "\\\\Kit\\\\m1.wav"}
s = xml0
for (row, col), f in WAV.items():
    old = f'<cell row="{row}" column="{col}" layer="0" filename="" type="samtempl">'
    assert old in s, old
    s = s.replace(old, f'<cell row="{row}" column="{col}" layer="0" filename="{f}" type="sample">')
PLAIN = s.encode("latin1")
m = re.search(r'(<cell row="3" column="0" layer="0" filename="[^"]*" type="sample">\s*<params )', s)
s_ms = s[:m.end()] + 'multisammode="1" ' + s[m.end():]
zones = "".join(f'        <cell row="{i}" filename="\\\\Kit\\\\m{i + 1}.wav" type="asset">\n'
                f'            <params asssrcrow="3" asssrccol="0" rootnote="{48 + 12 * i}"/>\n        </cell>\n' for i in range(3))
assert '        <cell type="song">' in s_ms
MULTI = s_ms.replace('        <cell type="song">', zones + '        <cell type="song">', 1).encode("latin1")


def zones_now():
    out = []
    for i in range(0x240):
        st = APP + 0x3078 + i * 0x28
        p = r.call(0x080460BA, st + 0x10)
        nm = r.cstr(p) if p else ""
        if nm:
            out.append((nm, r.get(st, 0xE8), r.get(st, 0xE9)))
    return out


# ------------------------------------------------------------------- GAP3-1: leaving either for Sample
C, cC = (2, 1), 0x21
stC = r.pad(*C)


def wav_pad():
    r.load(PLAIN)
    e.w32(stC + 0x20, FRAMES)                         # the WAV's frames, as its header gives them; then stock's
    r.call("sel_reset_cell", APP, r.ref(cC))           # fresh-header block's reset by mode and its re-send
    r.call(0x08099200, APP, C[0], C[1])
    for pid, v in ((0x6C, 1), (0x8E, 1), (0x8F, 1000), (0x90, 50000), (0x93, 1), (0xFA, 200)):
        r.set(cC, pid, v)                              # the user's reverse, loop, Start, Length, Launch Gate, fade


res = {}
for path in ((1, 0), (POS_WT, 0), (POS_OSC, 0), (POS_OSC, POS_WT, 0)):
    wav_pad()
    r.posts.clear()
    for pos in path[:-1]:
        r.set(cC, P_MODE, pos)
    before = len(r.posts)
    r.resets.clear()
    r.set(cC, P_MODE, path[-1])
    every = [p for p in r.posts if p[1] == 0x201 and p[0] == "p"]      # all the round trip sent the engine pad
    posts = [p for p in r.posts[before:] if p[1] == 0x201]              # its last step
    start = ([p[3] for p in every if p[2] == 0x8F] or [1000])[-1]       # (the user's, if nothing since)
    length = ([p[3] for p in every if p[2] == 0x90] or [50000])[-1]
    res[path] = dict(store=r.store(stC), posts=posts, resets=list(r.resets), src=r.source(*C),
                     end=r.end_point(*C, start, length), every=every)
ref = res[(1, 0)]
FIELDS = (0x8B, 0x8F, 0x90, 0x91, 0x92, 0x93, 0x8E)          # what stock's reset by mode for Sample sets (+ the mode)
check(f"stock's own round trip Sample -> Clip -> Sample on a Sample pad (frames {FRAMES}, the user's Start 1000 / Length "
      f"50000 / loop / reverse / Launch Gate / fade 200): Start 0, Length and loop end {FRAMES}, loop off, Launch Trigger; "
      f"Reverse and fade kept ({ {hex(k): v for k, v in ref['store'] if k in FIELDS + (0x6C, 0xFA)} })",
      [dict(ref["store"])[k] for k in FIELDS + (0x6C, 0xFA)] == [0, 0, FRAMES, 0, FRAMES, 0, 0, 1, 200] and ref["end"] == FRAMES)
for path, name in (((POS_WT, 0), "Wavetable"), ((POS_OSC, 0), "Oscillator"), ((POS_OSC, POS_WT, 0), "Oscillator, Wavetable")):
    v = res[path]
    sv, sr = dict(v["store"]), dict(ref["store"])
    ids_v = [(p[0], p[2]) for p in v["posts"]]
    ids_r = [(p[0], p[2]) for p in ref["posts"]]
    vdiff = sorted({p[2] for p, q in zip(v["posts"], ref["posts"]) if p != q} - J3)
    sdiff = sorted(k for k in set(sv) | set(sr) if k not in J3 and sv.get(k) != sr.get(k))
    check(f"GAP3-1 Sample -> {name} -> Sample: the last step is stock's mode change into Sample (a reset by mode from the "
          f"mode-change site, the engine pad's reset, the store re-sent: the posts of stock's round trip's last step, "
          f"{len(ids_r)}, in the same order); Start 0, Length {FRAMES}, loop end {FRAMES}, loop off, Launch Trigger, as "
          f"stock's round trip leaves them",
          len(v["resets"]) == 1 and ids_v == ids_r and ("reset", 0) in [(p[0], p[2]) for p in v["posts"]]
          and all(sv[k] == sr[k] for k in FIELDS), (v["resets"], len(ids_v), len(ids_r), {hex(k): (sv.get(k), sr.get(k)) for k in FIELDS}))
    check(f"... the engine is sent Length {FRAMES} (stock's end point: the file's end, {v['end']}), a note gets stock's "
          f"source ({v['src']}); the only other differences from stock's round trip are Reverse / fade (entering "
          f"{name.split(',')[0]} turned them off) and 0x8d (Clip's reset sets it in stock's): {[hex(k) for k in sdiff]}",
          v["end"] == FRAMES and v["src"] == "stock" and set(sdiff) <= {0x6C, 0xFA, 0x8D, 0xA0, 0x3C}
          and set(vdiff) <= {0x6C, 0xFA, 0x8D, 0xA0, 0x3C} and sv[P_OSC] == 0 and sv[P_WT] <= 0,
          (v["end"], v["src"], sdiff, vdiff, sv.get(P_OSC), sv.get(P_WT)))
    START = {(0xA0, 2), (0x165, 12), (0x3C, 800)}
    sent = {(p[2], p[3]) for p in v["every"]} & START
    want = START if path[0] == POS_WT else {(0xA0, 2)}
    check(f"... its first time as {name.split(',')[0]}: the starting values reach the engine pad through stock's set "
          f"({sorted((hex(i), x) for i, x in sent)}) and stay in the store back in Sample (Poly Mode {sv.get(0xA0)}, "
          f"Attack {sv.get(0x3C)}); stock's round trip sends none of them (its posts of 0xa0 / 0x3c / 0x165: "
          f"{sorted({(hex(p[2]), p[3]) for p in ref['every'] if p[2] in (0xA0, 0x3C, 0x165)})})",
          sent == want and sv.get(0xA0) == 2 and sv.get(0x3C) == (800 if path[0] == POS_WT else sr.get(0x3C))
          and not {(p[2], p[3]) for p in ref["every"]} & START, (sent, sv.get(0xA0), sv.get(0x3C)))

# ------------------------------------------------------------------- GAP3-2: a Multisample pad made either
M, cM = (3, 0), 0x30
stM = r.pad(*M)
r.load(MULTI)
check("setup: the Multisample pad (3,0): m1.wav, 0xea on, three zones in the asset list",
      r.get(stM, P_MULTISAM) == 1 and len(zones_now()) == 3 and r.fname(stM).endswith("m1.wav"), (r.get(stM, P_MULTISAM), zones_now()))
ms = {}
for pos in (1, POS_WT, POS_OSC):
    r.load(MULTI)
    r.loads.clear()
    r.set(cM, P_MODE, pos)
    after = dict(zones=zones_now(), multi=r.get(stM, P_MULTISAM), file=r.fname(stM), loads=list(r.loads),
                 table=r.call("wt_pad_table", stM), osc=r.get(stM, P_OSC), mode=r.get(stM, P_MODE))
    x = r.save()
    after["assets"] = len(re.findall(rb'type="asset"', x))
    r.loads.clear()
    r.load(x)
    after["reload"] = list(r.loads)
    ms[pos] = after
for pos, name in ((POS_WT, "Wavetable"), (POS_OSC, "Oscillator")):
    v, c = ms[pos], ms[1]
    check(f"GAP3-2 a Multisample pad made {name}: dissolved as by stock's own mode change (Clip): no zones left, 0xea off, "
          f"zone 0's file the pad's and loaded ({v['loads']}), no asset cell saved, a reload loads that file alone",
          v["zones"] == c["zones"] == [] and v["multi"] == c["multi"] == 0 and v["file"] == c["file"]
          and v["loads"] == c["loads"] and v["assets"] == c["assets"] == 0 and v["reload"] == c["reload"],
          (v, c))
    check(f"... and it is {name} (a Sample pad underneath)", v["mode"] == 0 and (v["table"] == 0 if pos == POS_WT else v["osc"] == 1),
          (v["mode"], v["table"], v["osc"]))

# ------------------------------------------------------------------- GAP3-3: a recording finished onto one
A, cA = (1, 0), 0x10
stA = r.pad(*A)
GLOBAL = APP + 0x8C90
rec = {}
for name, setup in (("Wavetable", ((P_MODE, POS_WT), (P_WT, 7))), ("Oscillator", ((P_MODE, POS_OSC), (P_OSC, 3), (P_WIDTH, 30)))):
    for label, quant, thresh, want_mode in (("Rec Quant None", 8, 0, 0), ("Rec Quant 1 bar", 3, 0, 1),
                                            ("Rec Quant 1 bar, threshold on", 3, 500, 0)):
        r.load(PLAIN)
        for pid, v in setup:
            r.set(cA, pid, v)
        before = r.source(*A)
        r.call(0x08093ECC, GLOBAL, 0x98, quant)
        r.call(0x08093ECC, GLOBAL, 0xCF, thresh)
        r.call(0x08093ECC, GLOBAL, 0xE1, 0)
        uc.mem_write(MSGBUF + 0x300, b"RC001.wav\0")
        r.call(0x0804607C, stA + 0x18, MSGBUF + 0x300)       # the recording's file, named at its start
        state = r.call(0x0809A778, APP, r.ref(cA))
        uc.mem_write(state + 9, b"\x01")                       # the pad is recording
        r.call(0x0809D418, APP, r.ref(cA))                      # engine message 0x26: the recording is done
        sA = dict(r.store(stA))
        got = (uc.mem_read(stA + 8, 1)[0], r.fname(stA), sA[P_MODE], sA[P_OSC], sA[P_WT], sA[P_WIDTH], before, r.source(*A))
        keep = (0, -7, 50) if name == "Wavetable" else (0, 0, 30 | 3 << 7)
        rec[(name, label)] = got
        check(f"GAP3-3 a recording finished onto an empty {name} pad ({label}): a type-3 pad with the take, mode "
              f"{'Clip' if want_mode else 'Sample'} as stock gives it, neither selector in use (kept: P_WT "
              f"{keep[1]}, Width {keep[2]}), and a note gets stock's source (before: the {name}'s)",
              got == (3, "RC001.wav", want_mode) + keep + ("fake", "stock"), got)

# ------------------------------------------------------------------- GAP3-5: left and picked again
bad = []
for pad_rc, xml in (((1, 0), PLAIN), ((0, 0), PLAIN)):
    cid, st = pad_rc[0] << 4 | pad_rc[1], r.pad(*pad_rc)
    for back, setup, vias in ((POS_WT, ((P_WT, 7),), (0, 1, 3, 4, 5, 6, POS_OSC)),
                              (POS_OSC, ((P_OSC, 3), (P_WIDTH, 30)), (0, 2, 6, POS_WT))):
        for via in vias:
            r.load(xml)
            r.set(cid, P_MODE, back)
            for pid, v in setup:
                r.set(cid, pid, v)
            before = {k: r.get(st, k) for k in (0x192, 0x193, 0x163, 0x165, 0x13F, 0x140, 0x141, 0x142)}
            r.set(cid, P_MODE, via)
            mid = (r.get(st, P_WT), r.get(st, P_OSC), r.call("wt_pad_table", st))
            r.set(cid, P_MODE, back)
            after = {k: r.get(st, k) for k in (0x192, 0x193, 0x163, 0x165, 0x13F, 0x140, 0x141, 0x142)}
            sel = (r.get(st, P_WT), r.call("wt_pad_table", st)) if back == POS_WT else (r.get(st, P_OSC), r.get(st, P_WIDTH))
            want = (7, 6) if back == POS_WT else (3, 30)
            if sel != want or after != before or (via not in (POS_WT, POS_OSC) and (mid[0] > 0 or mid[1] > 0)):
                bad.append((pad_rc, back, via, mid, sel))
check("GAP3-5 Wavetable (table 7) left for Sample / Clip / ChopShop / Granular / New Rec / New Multi / Oscillator and "
      "picked again: table 7; the Oscillator (Shape 3, Width 30) left for Sample / Slicer / New Multi / Wavetable and "
      "picked again: Shape 3, Width 30; the other rows as they were; in between neither selector in use - on an empty "
      "pad and on one with a WAV", not bad, bad)
r.load(PLAIN)
r.set(cA, P_MODE, POS_WT); r.set(cA, P_WT, 12)
r.set(cA, P_MODE, POS_OSC); r.set(cA, P_OSC, 4); r.set(cA, P_WIDTH, 70)
r.set(cA, P_MODE, 1)
x = r.save()
attrs = dict(re.findall(rb'(\w+)="([^"]*)"', re.search(rb'<cell row="1" column="0" layer="0"[^>]*>\s*<params ([^>]*)/>', x)[1]))
for pid in (P_WT, P_OSC, P_WIDTH):
    r.call(0x08093ECC, stA, pid, 2)                    # scribbled: the load must put each back
r.load(x)
r.set(cA, P_MODE, POS_WT)
t = r.get(stA, P_WT)
r.set(cA, P_MODE, POS_OSC)
o = (r.get(stA, P_OSC), r.get(stA, P_WIDTH))
check(f"... across a Save and a load (a Clip pad saved with wtwave=\"{attrs.get(b'wtwave', b'').decode()}\" oscwidth="
      f"\"{attrs.get(b'oscwidth', b'').decode()}\", no oscshape): Wavetable gives table 12 again, the Oscillator Shape 4, "
      f"Width 70", t == 12 and o == (4, 70) and b"oscshape" not in attrs, (t, o, attrs.get(b"wtwave"), attrs.get(b"oscwidth")))

print(f"\n{fails} failure(s) ({time.time() - t0:.0f} s)" if fails else f"\nall passed ({time.time() - t0:.0f} s)")
sys.exit(1 if fails else 0)
