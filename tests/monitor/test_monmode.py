"""Tools > Main "Monitoring:" Off / On (2.6): whether the title bar shows its CPU / RAM readout (monitor.c, monitor.h).

Owner, 2.6: "a new option in 'tools' menu. 'Monitoring ON/OFF'. Monitoring ON shows the Cxx% Rxx% on top right of the
screen in the bar. Nothing appears when OFF. Default is ON."

Real firmware runs for (fwrig, the whole firmware booted): the app's registration (chopmode_b2.c chop_rows_register ->
mon_register) and global defaults (master.c, the store entry); the Tools screen opened as the GUI opens it
(FUN_0809eaec), its refresh FUN_080c5180 and page builder (-> chop_pages -> chop_rows_page -> mon_rows), its list widget;
a row turned as the list tells the view (notify 0x3c -> app message 0x6e -> stock's set and settings save, the disk
task writing settings.tml); a reboot that reads that file back with stock's own request (FUN_08090dd4, as the app's
boot at 0x080a2398); the GUI frame (wt_poll_b2 -> mon_frame) and the audio block (-> mon_block); a pad playing a WAV.
Under emu (test_monitor.py's rig): the status bar's progress box drawn by stock's code and by the readout's, against the
stock image's own box.
Checked: the row on Tools Main after Theme, before 2.8's Clips Order (with bank 2 only), registered as Live Mode is (an
Off / On list, saved in settings.tml as "monitoring"); On by default, on a fresh card and whenever settings.tml has no
value or another value than 0; a turn writes the setting and saves settings.tml as a turn of Theme does; Off survives a
reboot; Off: the box is stock's (its vtable, its pixels, playing / stopped / red figures), no readout, the audio side's
work skipped (a cost ceiling); On: the readout as 2.6 (test_monitor.py); without bank 2 no row, no registration, no
readout; audio the same bytes On and Off.
NOT checked: the panel itself (the owner's unit).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import struct
import zlib

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from unicorn.arm_const import UC_ARM_REG_SP

import fwrig
from emu import BASE, RET, Emu

IMG = fwrig.IMAGE
STOCK = "firmware/BLACKBOX-3.1.9.bin"
img, stock = open(IMG, "rb").read(), open(STOCK, "rb").read()
B2 = open("out/bank2.bin", "rb").read()
B2LO = 0x08100000
APP, DISK, SCRATCH = fwrig.APP, fwrig.DISK_OBJ, fwrig.SCRATCH
SET = APP + 0x8C90
P_MON, P_LIVE, P_THEME, P_GORD = 0x16E, 0x1F0, 0x144, 0x196
R_MON = 12                                            # Monitoring's row: right after Theme, Clips Order (2.8) after it
MAIN = [0xBA, 0x1DB, 0xB4, 0xBB, 0xBC, 0xBD, 0x7F, 0xCD, 0xF6, 0xF7, 0x19B, 0x144]   # Tools Main (patches/master.py)
SCR_TOOLS, SCR_GRID = 0x25, 0x2C
TOOLS_OFF, LIST_OFF = 0x1FA58, 0x218                  # GUI + 0x1fa58 the Tools view, + 0x218 its list widget
L_COUNT, L_ROW, L_SEL, ROW, ROW_ID, ROW_VAL = 0x9868, 0x986C, 0x9884, 0x328, 0x40C, 0xE8 + 0x70
BAR_VT, BAR = 0x080F14D8, 0x450                       # the progress box: GUI + 0x450, stock's vtable
TAG_MSG = 0x080CFBA4
J3_PTR = 0x56800 + 0x3E104
SHOTS = os.environ.get("MON_SHOTS")
W, H = 320, 240
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


def info(text):
    print("INFO " + text)


def j3h(name):
    defs = dict(re.findall(r"#define (J3_\w+)\s+(.+?)(?:\s*/\*.*)?$", open("src/core/j3.h").read(), re.M))

    def ev(x):
        x = x.strip().rstrip("u")
        if x.startswith("("):
            a, b = x[1:-1].split("+")
            return ev(defs[a.strip()]) + ev(defs[b.strip()])
        return int(x.rstrip("u"), 16) if x.startswith("0x") else ev(defs[x])
    return ev(defs[name])


J3_MON = j3h("J3_MON")
M_PK, M_SPAN, M_HOT, M_TEXT = 26, 34, 37, 38           # struct mon (src/monitor/monitor.c)
MON_OFF = 0x80
sym = Emu(IMG, "out/cave.elf").sym

# ---------------------------------------------------------------- the image
check("mon_register, mon_rows, mon_frame and mon_block link in bank 2",
      all(s in sym and B2LO <= sym[s] < B2LO + len(B2) for s in ("mon_register", "mon_rows", "mon_frame", "mon_block")))
if "mon_register" not in sym:
    print(f"{fails} failed")
    sys.exit(1)


def bl_target(data, at):
    h1, h2 = struct.unpack_from("<HH", data, at - BASE)
    s = (h1 >> 10) & 1
    off = (s << 24) | ((1 - (((h2 >> 13) & 1) ^ s)) << 23) | ((1 - (((h2 >> 11) & 1) ^ s)) << 22) | ((h1 & 0x3FF) << 12) \
        | ((h2 & 0x7FF) << 1)
    return at + 4 + (off - (1 << 25) if s else off)


check("the Tools refresh's page builder call (bl @0x080c523a, stock's FUN_08098d40) goes to chop_pages, as the pad "
      "view's does (0x080b8956)", bl_target(stock, 0x080C523A) == 0x08098D40 and bl_target(img, 0x080C523A) ==
      sym["chop_pages"] & ~1 == bl_target(img, 0x080B8956) & ~1)
stock_ids = {int(x, 16) for x in open("research/stock_param_ids.txt").read().split() if x.startswith("0x")}
check("Monitoring's id 0x16e is one stock never registers", P_MON not in stock_ids)


# ---------------------------------------------------------------- the whole firmware
class Unit:
    def __init__(self, b2live=True, files=None):
        self.s = s = fwrig.Sim(IMG, b2live, dict(files or {}))
        assert s.ok, s.b.crashes
        self.e, self.uc = s.e, s.uc
        s.settle(3)
        self.gui = self.r32(0x24002E6C)
        self.tools, self.lst = self.gui + TOOLS_OFF, self.gui + TOOLS_OFF + LIST_OFF
        self.uc.mem_map(0x72000000, 0x20000)           # a drawing surface of our own (not memory on the unit)

    def r32(self, a):
        return self.e.r32(a) & 0xFFFFFFFF

    def tcall(self, fn, *args, count=80_000_000):
        s, uc = self.s, self.uc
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
        assert pc == RET, (hex(fn), hex(pc))
        uc.context_restore(saved)

    def steps(self, n=4):
        for _ in range(n):
            assert self.s.step(), self.s.b.crashes

    def setting(self, pid=P_MON):
        return self.s.setting(SET, pid)

    def entry_index(self, pid=P_MON):
        ents, n = self.r32(SET + 4), self.e.r16(SET + 0xA)
        ids = [self.e.r16(ents + 8 * i) for i in range(n)]
        return ids.index(pid) if pid in ids else None

    def reg(self, pid):
        """the registry's record: (type, label, names, xml) or None"""
        base = self.r32(0x2401F4FC)
        rec = bytes(self.uc.mem_read(base + 0x1C * pid, 0x1C))
        if not any(rec):
            return None
        _, typ, label, tab, n = struct.unpack_from("<HBxIII", rec)
        xml = struct.unpack_from("<I", rec, 0x18)[0]
        return typ, self.e.cstr(label), [self.e.cstr(self.r32(tab + 4 * i)) for i in range(n)], self.e.cstr(xml)

    def j3(self):
        return self.r32(self.r32(0x38800F70) + J3_PTR)

    def mon(self):
        return bytes(self.uc.mem_read(self.j3() + J3_MON, 0x30))

    def tools_tab(self, tab):
        self.tcall(0x0809EAEC, APP, SCR_GRID, 0, 0)
        self.steps(3)
        self.uc.mem_write(self.tools + 0xA5E0, bytes([tab]))
        self.tcall(0x0809EAEC, APP, SCR_TOOLS, 0, 0)
        self.steps(4)
        return self.rows()

    def rows(self):
        n = self.r32(self.lst + L_COUNT)
        return [(self.e.r16(self.lst + i * ROW + ROW_ID), self.r32(self.lst + i * ROW + ROW_VAL)) for i in range(n)]

    def turn(self, row, value):
        """the list's row `row` set to `value`, as the list tells the view (notify 0x3c: + 0xc value, + 0x10 the id)"""
        for o in (L_ROW, L_SEL):
            self.uc.mem_write(self.lst + o, struct.pack("<I", row))
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x3C, 0, TAG_MSG, 0, 0, value,
                                                        self.e.r16(self.lst + row * ROW + ROW_ID), 0))
        self.tcall(self.r32(self.r32(self.tools) + 0x30) & ~1, self.tools, SCRATCH + 0x7C0)
        self.steps(6)

    def show_row(self, row):
        self.tcall(0x080B9A68, self.lst, row)          # the list scrolled to the row, as a knob turn does
        self.tcall(0x080B9AB6, self.lst)
        self.steps(2)

    def frame(self, full, partial):
        surf, buf, dc = SCRATCH + 0xA00, 0x72000000, SCRATCH + 0xA40
        self.uc.mem_write(surf, struct.pack("<IHHBBH", buf, W, H, 5, 1, 1))
        self.uc.mem_write(buf, bytes(W * H))
        self.uc.mem_write(dc, struct.pack("<BBHII", full, partial, 0, surf, 0))
        assert self.s.call(0x080AB5B8, self.gui + 0x280, dc)[0], self.s.b.crashes
        return bytes(self.uc.mem_read(buf, W * H))

    def screen(self):
        base, over = self.frame(1, 0), self.frame(0, 1)
        return bytes(o or b for o, b in zip(over, base))

    def load_settings(self, data):
        """the settings file read back with stock's request (FUN_08090dd4), as the app's boot asks for it"""
        self.s.card.files["settings.tml"] = data
        self.uc.mem_write(SCRATCH + 0x300, b"settings.tml\0")
        assert self.s.call(0x08090DD4, DISK, SCRATCH + 0x300)[0]
        self.steps(6)

    def saved(self):
        return self.s.card.written.pop(b"settings.tml", None)


def png(path, pics, pal):
    S, gap = 2, 6
    rows = []
    for k, p in enumerate(pics):
        rows += [p[y * W:(y + 1) * W] for y in range(len(p) // W)] + ([bytes(W)] * gap if k < len(pics) - 1 else [])
    raw = bytearray()
    for r in rows:
        line = b"".join(bytes((pal[c] >> 16 & 255, pal[c] >> 8 & 255, pal[c] & 255)) * S if 0 < c < 34 else
                        bytes((pal[2] >> 16 & 255, pal[2] >> 8 & 255, pal[2] & 255)) * S for c in r)
        for _ in range(S):
            raw += b"\0" + line

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W * S, len(rows) * S, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))


BOX = (256, 0, 320, 20)                                # the progress box's rows on the composed frame (top right)


def crop(px, box):
    x0, y0, x1, y1 = box
    return b"".join(px[y * W + x0:y * W + x1] for y in range(y0, y1))


# ---- bank 2 live, a fresh card
u = Unit()
mon_vt = sym["mon_vt"]
check("a fresh card: Monitoring On (1) in the global store, at the defaults' place (index 43, mon_frame's first look)",
      u.setting() == 1 and u.entry_index() == 43, (u.setting(), u.entry_index()))
live, mon = u.reg(P_LIVE), u.reg(P_MON)
check(f"registered as Live Mode is (its sibling Off / On setting): an Off / On list labelled 'Monitoring:', saved as "
      f"'monitoring' ({mon})", mon is not None and live is not None and mon[0] == live[0] and mon[1:] ==
      ("Monitoring:", ["Off", "On"], "monitoring") and live[2] == ["Off", "On"], (mon, live))
main = u.tools_tab(0)
check("Tools Main: stock's twelve rows (Headphone .. Theme), then Monitoring, On, then Clips Order", [r for r, _ in main] ==
      MAIN + [P_MON, P_GORD] and main[R_MON][1] == 1, [(hex(r), v) for r, v in main])
tabs_b2 = [[r for r, _ in u.tools_tab(t)] for t in (1, 2, 3)]
check("the box shows the readout (mon_vt on it, a text worked out)",
      u.r32(u.gui + BAR) == mon_vt and u.mon()[M_TEXT] != 0, (hex(u.r32(u.gui + BAR)), u.mon()[M_TEXT:]))
pal = [u.r32(0x24000000 + 4 * i) for i in range(34)]
u.tools_tab(0)
u.show_row(12)
shot_on = u.screen()
title_on = crop(shot_on, BOX)

# a turn: Off, as a knob turn on the row does; then Theme turned the same way (a sibling: the same set, the same save)
u.saved()
dirty = []
h = u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s_, d: dirty.append(1), begin=sym["mon_frame"] & ~1,
                  end=sym["mon_frame"] & ~1)
u.turn(12, 0)
u.uc.hook_del(h)
f_off = u.saved()
rows_off = u.rows()
check("turned Off: the setting 0, the row reads 0 (Off), settings.tml saved with monitoring=\"0\" by stock's set path",
      u.setting() == 0 and rows_off[R_MON] == (P_MON, 0) and f_off is not None and b'monitoring="0"' in f_off,
      (u.setting(), rows_off[R_MON:], f_off is not None))
u.turn(11, 2)
f_theme = u.saved()
check("Theme turned the same way: set and settings.tml saved the same way (the siblings' feedback)",
      u.setting(P_THEME) == 2 and f_theme is not None and b'theme="2"' in f_theme and b'monitoring="0"' in f_theme)
u.turn(11, 0)
u.saved()
mv = u.mon()
check("Off: the box has stock's vtable back; the readout's state Off (MON_OFF), its text emptied, the spans empty",
      u.r32(u.gui + BAR) == BAR_VT and mv[M_HOT] == MON_OFF and mv[M_TEXT] == 0 and mv[M_PK:M_PK + 10] == bytes(10)
      and mv[8:24] == bytes(16), (hex(u.r32(u.gui + BAR)), mv.hex()))
u.show_row(12)
shot_off = u.screen()
title_off = crop(shot_off, BOX)
check("Off: nothing in the box where the readout was (the title bar's top right)", title_on != title_off
      and any(title_on) and not any(c not in (0,) for c in title_off), (sum(map(bool, title_on)), sum(map(bool, title_off))))

# ---- audio: the same bytes with the readout On and Off
def project(u_):
    ran, one, x = u_.s.save_project()
    x = x.decode("utf-8")
    m = re.search(r'<cell row="0" column="0" layer="0" filename="" type="samtempl">', x)
    return x.replace(m.group(0), '<cell row="0" column="0" layer="0" filename="\\\\Kit\\\\s0.wav" type="sample">').encode()


def audio(off):
    a = Unit(files={"s0.wav": fwrig.wav16(96000, seed=3)})
    assert a.s.request_load(project(a))[0]
    for k in range(60):
        assert a.s.step(gui=k % 3 == 0), a.s.b.crashes
    if off:
        a.s.setting(SET, P_MON, 0)
    a.steps(2)
    a.s.pad_msg(0x42, 0, 0, 60, 127)
    out, spans = [], []
    for k in range(200):
        assert a.s.step(gui=k % 4 == 0), a.s.b.crashes
        out.append(a.s.out())
        spans.append(a.mon()[M_SPAN])
    return b"".join(out), spans, a


import hashlib
on_pcm, on_spans, _ = audio(False)
off_pcm, off_spans, a_off = audio(True)
check(f"audio: 200 blocks of a pad playing, the same bytes with Monitoring On and Off "
      f"(sha256 {hashlib.sha256(on_pcm).hexdigest()[:16]}), and not silence", on_pcm == off_pcm and any(on_pcm),
      (hashlib.sha256(on_pcm).hexdigest()[:16], hashlib.sha256(off_pcm).hexdigest()[:16]))
check("Off: the audio side kept still (its span never moves); On: it moved (94 blocks a span)",
      set(off_spans) == {0} and max(on_spans) >= 2, (set(off_spans), max(on_spans)))
cost_off = [0]
mb = sym["mon_block"] & ~1
mb_end = min(a & ~1 for a in sym.values() if a & ~1 > mb)     # the next function: its first instructions are not mon_block's
hk = a_off.uc.hook_add(UC_HOOK_CODE, lambda *x: cost_off.__setitem__(0, cost_off[0] + 1), begin=mb, end=mb_end - 2)
a_off.s.audio_block()
a_off.uc.hook_del(hk)
check(f"Off: mon_block costs {cost_off[0]} instructions a block (at most 16; On: at most 48, test_monitor.py)",
      0 < cost_off[0] <= 16, cost_off[0])

# ---- a reboot: Off is read back from settings.tml; a missing or other value is On
b = Unit(files={"settings.tml": f_off})
check("rebooted, before settings.tml is read: the defaults' On", b.setting() == 1)
b.load_settings(f_off)
b.steps(4)
check("rebooted with the Off file (stock's settings request): Monitoring Off, the box stock's (never mon_vt), no text",
      b.setting() == 0 and b.r32(b.gui + BAR) == BAR_VT and b.mon()[M_TEXT] == 0 and b.mon()[M_HOT] == MON_OFF,
      (b.setting(), hex(b.r32(b.gui + BAR)), b.mon().hex()))
rows_b = b.tools_tab(0)
check("... and Tools Main shows it Off", rows_b[R_MON] == (P_MON, 0), rows_b[R_MON:])
for what, data, want in (("no 'monitoring' attribute (a file from before 2.6)", f_off.replace(b' monitoring="0"', b""), 1),
                         ('monitoring="7"', f_off.replace(b'monitoring="0"', b'monitoring="7"'), 7),
                         ('monitoring="-1"', f_off.replace(b'monitoring="0"', b'monitoring="-1"'), -1),
                         ('monitoring="2"', f_off.replace(b'monitoring="0"', b'monitoring="2"'), 2),
                         ('monitoring="1000"', f_off.replace(b'monitoring="0"', b'monitoring="1000"'), 1000),
                         ('monitoring="1"', f_off.replace(b'monitoring="0"', b'monitoring="1"'), 1),
                         ('monitoring="0"', f_off, 0)):
    b.load_settings(data)
    b.steps(2)
    v = b.setting()
    v = v - (1 << 32) if v >= 1 << 31 else v
    on = b.r32(b.gui + BAR) == mon_vt and b.mon()[M_TEXT] != 0
    check(f"settings.tml with {what}: value {v}, Monitoring {'On' if want else 'Off'}", v == want and on == (want != 0),
          (v, on))
    # the row shows the state the readout uses (On for any value but 0), not stock's clamp of the raw value
    row = b.tools_tab(0)[R_MON]
    check(f"... and Tools Main's row reads {'On' if want else 'Off'}, as the readout", row == (P_MON, int(want != 0)), row)

# a hand-edited value, then turned on the row: Off saves 0, On saves 1, exactly as from a stock value
b.load_settings(f_off.replace(b'monitoring="0"', b'monitoring="-1"'))
b.steps(2)
b.tools_tab(0)
b.saved()
b.turn(12, 0)
f_t0 = b.saved()
b.turn(12, 1)
f_t1 = b.saved()
check("from monitoring=\"-1\" (row On): turned Off saves monitoring=\"0\", turned On again saves monitoring=\"1\"; "
      "the setting 0 then 1, the readout Off then On",
      f_t0 is not None and b'monitoring="0"' in f_t0 and f_t1 is not None and b'monitoring="1"' in f_t1
      and b.setting() == 1 and b.rows()[R_MON] == (P_MON, 1) and b.r32(b.gui + BAR) == mon_vt,
      (f_t0 is not None, f_t1 is not None, b.setting(), b.rows()[R_MON:]))

# ---- without bank 2: no row, no registration, no readout
n = Unit(b2live=False)
main_n = [r for r, _ in n.tools_tab(0)]
tabs_n = [[r for r, _ in n.tools_tab(t)] for t in (1, 2, 3)]
check("no bank 2: Tools Main is stock's twelve rows, nothing registered on 0x16e (nobody else's id either)",
      main_n == MAIN and n.reg(P_MON) is None, ([hex(r) for r in main_n], n.reg(P_MON)))


def table(tab):
    """the tab's rows in the image's Tools tables (0x080eed18, 36 ids a tab): what stock's page builder lists"""
    out = []
    for k in range(36):
        v = struct.unpack_from("<H", img, 0x080EED18 + 0x48 * tab + 2 * k - BASE)[0]
        if not v:
            return out
        out.append(v)


PGM = [0xB1, 0xB3]                                    # MIDI's PGM Out and PGM Ch, last there, with bank 2 (2.12, test_pgm.py)
check("no bank 2: Rec, MIDI and Clock the same rows as with bank 2, each its table's (stock's page builder's list; "
      "only Main gets the row, only with bank 2; MIDI's two of 2.12 the same way)", tabs_n == [table(t) for t in (1, 2, 3)]
      and tabs_b2 == [table(1), table(2) + PGM, table(3)] and main_n == table(0), (tabs_n, tabs_b2))
n.s.setting(SET, P_LIVE, 0)
n.uc.mem_write(SCRATCH + 0x300, b"settings.tml\0")
n.s.call(0x08090CBC, DISK, SCRATCH + 0x300, SET)
n.steps(3)
f_n = n.saved()
check("no bank 2: settings.tml saved without a 'monitoring' attribute (stock's writer skips an unregistered entry)",
      f_n is not None and b"monitoring" not in f_n and b"midilivemode" in f_n)
n.load_settings(f_off)
check("no bank 2: an Off settings.tml read back changes nothing on screen (the box stock's, the readout's state "
      "untouched)", n.r32(n.gui + BAR) == BAR_VT and n.mon() == bytes(0x30), (hex(n.r32(n.gui + BAR)), n.mon().hex()))
# ---- the Tools view's page builder goes through chop_pages: its address gives fw_cell's dummy store (app + 0x8cf8, the
# pad getter's), which counts as no cell. Whatever the dummy holds (a Slicer with Chop, an Oscillator or a Wavetable
# selector), the Rec tab keeps the rows it has with an empty dummy, which are stock's page builder's (the image's table)
DUMMY, P_MODE, P_CHOP, P_OSC, P_WT, MODE_SLICER, MODE_SAMPLE = APP + 0x8CF8, 0x8B, 0x14D, 0x13D, 0x18B, 2, 0
for unit, label in ((b, "bank 2"), (n, "no bank 2")):
    rec0 = unit.tools_tab(1)
    for what, plant in (("Slicer + Chop", ((P_MODE, MODE_SLICER), (P_CHOP, 2))),
                        ("Oscillator Saw", ((P_MODE, MODE_SAMPLE), (P_CHOP, 0), (P_OSC, 1))),
                        ("Wavetable 1", ((P_MODE, MODE_SAMPLE), (P_OSC, 0), (P_WT, 1)))):
        for pid, v in plant:
            unit.s.setting(DUMMY, pid, v)
        held = all(unit.s.setting(DUMMY, pid) == v for pid, v in plant)
        rec = unit.tools_tab(1)
        check(f"{label}: the dummy store holding {what}: Tools Rec's rows and values unchanged, stock's table's",
              held and rec == rec0 and [r for r, _ in rec] == table(1),
              (held, [(hex(r), v_) for r, v_ in rec if (r, v_) not in rec0]))
    for pid in (P_MODE, P_CHOP, P_OSC, P_WT):
        unit.s.setting(DUMMY, pid, 0)

if SHOTS:
    os.makedirs(SHOTS, exist_ok=True)
    png(os.path.join(SHOTS, "tools_monitoring_on.png"), [shot_on], pal)
    png(os.path.join(SHOTS, "tools_monitoring_off.png"), [shot_off], pal)

# ---------------------------------------------------------------- the box, pixel for pixel (test_monitor.py's rig)
GUIE = 0xC0D00000
SB, BARE = GUIE + 0x280 + 0x3C, GUIE + 0x450
SURF_BUF, SURF, DC = 0xC0200000, 0xC0300000, 0xC0300100
HEAP0, MASTER, J3 = 0xC0800000, 0xC0C00000, 0xC0A00000
HEAP_TOP, PERM_LOW, METER, DMA2D = 0x24000088, 0x2400008C, 0x2405FFD0, 0x52001000
MON = J3 + J3_MON


class Rig:
    def __init__(self, image=IMG, monitoring=None):
        e = self.e = Emu(image, "out/cave.elf")
        uc = e.uc
        for a, n_ in ((0x00000000, 0x10000), (0x20000000, 0x80000), (0x30000000, 0x48000), (0x38000000, 0x10000),
                      (0x38800000, 0x1000), (0x58024000, 0x1000), (0x50003000, 0x1000), (0xC0000000, 0x4000000),
                      (DMA2D, 0x1000)):
            uc.mem_map(a, n_)
        uc.mem_write(0x24000000, stock[0x080F1D80 - BASE:0x080F1D80 - BASE + 0xF8])
        e.w32(0x24001FAC + 0xA8, DMA2D)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 3)
        self.heap = HEAP0
        e.stub(0x0804436C, lambda: uc.reg_write(UC_ARM_REG_R0, self.alloc(e.arg(0))))
        uc.mem_write(0x580244E0, struct.pack("<I", 1 << 28))
        e.w32(0x38800F70, MASTER)
        e.w32(0x38800F74, MASTER ^ 0x5052534D)
        e.w32(MASTER + 0x56800 + 0x3E104, J3)
        uc.mem_write(J3, bytes(0x6000))
        for fn in ("lfo_tick", "insert_tick", "stretch_tick", "repeat_tick"):
            if fn in e.sym:
                e.stub(e.sym[fn] & ~1)
        e.stub(0x08053164, value=0)
        uc.mem_write(0x2405FF70, bytes(0x60))
        e.w32(HEAP_TOP, 0xC4000000 - 0x80000)
        e.w32(PERM_LOW, 0xC4000000 - 0x180000)
        e.meter_up()
        if monitoring is not None:                     # the app's global settings store with the one entry
            e.call(0x08093E30, SET)
            e.call(0x08093E6A, SET, 48)                # room for 48 entries (FUN_0804436c: the rig's allocator)
            for k in range(43):                        # Monitoring at its place in the booted store (index 43)
                e.call(0x08093EF6, SET, 0x300 + k, 0)
            e.call(0x08093EF6, SET, P_MON, monitoring)
        st = self.alloc(0x30)
        e.call(0x08093E30, st)
        for pid, v in ((0xC0, 0), (0x86, 16)):
            e.call(0x08093EF6, st, pid, v)
        e.stub(0x08097CE8, value=st)
        e.stub(0x08097860, lambda: uc.mem_write(e.arg(0), struct.pack("<iii", 0, 0, -100)))
        e.stub(0x0809B798, value=0)
        e.stub(0x0809AD74, lambda: uc.mem_write(e.arg(2), b"Seq 1\0"))
        uc.mem_write(GUIE, bytes(0x1000))
        e.call(0x080AB614, SB, count=5_000_000)
        uc.mem_write(APP + 0x8CB8, b"\1")
        uc.mem_write(APP + 0x8CA4, bytes([SCR_GRID]))
        uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, 0x12))
        uc.mem_write(APP + 0x18, struct.pack("<IH", 0x080EAF38, 0))
        e.w32(0x2400A9C0 + 0x9A74, 0xC0600000)
        uc.mem_write(0xC0600000 + 0x28D78, struct.pack("<q", 9 * 960 + 480))
        self.free(23 << 20)
        e.call(0x080AB78C, SB, 0, count=5_000_000)
        e.w32(0x24002E6C, GUIE)

    def _dma2d_cr(self, uc, access, addr, size, value, _):
        cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
        if cr & 1:
            uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    def _dma2d(self, uc, access, addr, size, value, _):   # a register-to-memory fill, done at once
        if addr != DMA2D or not value & 1:
            return
        r_ = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]
        nlr, omar, oor = r_(0x44), r_(0x3C), r_(0x40) & 0xFFFF
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        assert (value >> 16) & 7 == 3
        bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}[r_(0x34) & 7]
        for y in range(nl):
            uc.mem_write(omar + y * (pl + oor) * bpp, r_(0x38).to_bytes(4, "little")[:bpp] * pl)
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def alloc(self, n_):
        n_ = max((n_ + 15) & ~15, 16)
        a, self.heap = self.heap, self.heap + n_
        self.e.uc.mem_write(a, bytes(n_))
        return a

    def free(self, n_):
        self.e.uc.mem_write(APP + 0xE988, struct.pack("<q", n_))

    def set(self, v):
        self.e.call(0x08093ECC, SET, P_MON, v & 0xFFFFFFFF)

    def blocks(self, k, load=None):
        e = self.e
        for _ in range(k):
            if load is not None:
                e.w32(METER + 8, (e.r32(METER + 8) + load) & 0xFFFFFFFF)
                e.uc.mem_write(METER + 0x14, struct.pack("<H", (e.r16(METER + 0x14) + 1) & 0xFFFF))
            e.call("duck_block", 0xC0600000, 0, 0)

    def poll(self):
        self.e.call("wt_poll", count=400_000_000)

    def text(self):
        return bytes(self.e.uc.mem_read(MON + M_TEXT, 10)).split(b"\0")[0].decode()

    def dirty(self):
        d = self.e.r8(BARE + 0x32)
        self.e.uc.mem_write(BARE + 0x32, b"\0")
        return d

    def value(self, v):
        self.e.call(0x080BE784, BARE, v)

    def draw(self):
        e = self.e
        out = []
        for full, part in ((1, 0), (0, 1)):
            e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF, W, H, 5, 1, 1))
            e.uc.mem_write(SURF_BUF, bytes(W * H))
            e.uc.mem_write(DC, struct.pack("<BBHII", full, part, 0, SURF, 0))
            e.call(e.r32((e.r32(SB) & 0xFFFFFFFF) + 4) & 0xFFFFFFFF, SB, DC, count=50_000_000)
            out.append(bytes(e.uc.mem_read(SURF_BUF, W * H)))
        return tuple(out)

    def count(self, fn, lo, hi):
        k = [0]
        h_ = self.e.uc.hook_add(UC_HOOK_CODE, lambda *a: k.__setitem__(0, k[0] + 1), begin=lo, end=hi)
        fn()
        self.e.uc.hook_del(h_)
        return k[0]


ref = Rig(STOCK)                                       # the stock image's own box
mon_vt = sym["mon_vt"]


def stock_box(v, free=23 << 20):
    ref.free(free)
    ref.e.call(0x080AB78C, SB, 0, count=5_000_000)
    ref.value(v)
    return ref.draw()


def meter(r, s_, n_):
    r.e.w32(METER + 8, s_)
    r.e.uc.mem_write(METER + 0x14, struct.pack("<H", n_))
    r.e.uc.mem_write(METER + 0x21, bytes([1]))


# On, then Off: the box stock's on several states, the readout red (C and R above 80 %) before it went
r = Rig(monitoring=1)
meter(r, 100 * 380, 100)
r.poll()
r.blocks(4 * 94, 850)                                  # C 85 %
r.e.w32(PERM_LOW, (r.e.r32(HEAP_TOP) & 0xFFFFFFFF) - 0x14000)    # R past 80 %
r.blocks(94, 850)
r.poll()
red = r.text()
r.value(450)
on_px = r.draw()
check(f"On: the readout shows, red (both figures above 80 %: {red!r}), and differs from stock's box",
      r.e.r8(MON + M_HOT) == 3 and on_px != stock_box(450), (red, r.e.r8(MON + M_HOT)))
r.dirty()
r.set(0)
r.poll()
check("turned Off: the next frame puts stock's vtable back on the box and asks for one redraw",
      r.e.r32(BARE) == BAR_VT and r.dirty() == 1)
r.poll()
check("... and the frames after it ask for nothing", r.dirty() == 0)
same = []
for v in (450, 0, 999, 1100, -100, -200):
    r.value(v)
    same.append(r.draw() == stock_box(v))
check("Off: the title bar, both passes, pixel for pixel the stock image's (playing at 45 % / 0 / 99.9 %, 1100, "
      "stopped -100, -200)", all(same), same)
r.free(200 << 20)
r.e.call(0x080AB78C, SB, 0, count=5_000_000)
r.value(450)
check("Off with stock's red card figure up (200MB): the stock image's pixels", r.draw() == stock_box(450, 200 << 20))
r.free(23 << 20)
r.e.call(0x080AB78C, SB, 0, count=5_000_000)
hot_before = bytes(r.e.uc.mem_read(MON, 0x30))
blk = r.count(lambda: r.blocks(1, 850), mb, mb_end - 2)
frm = r.count(lambda: r.e.call("mon_frame", J3), B2LO, B2LO + len(B2))
check(f"Off: an audio block costs {blk} instructions in mon_block (at most 16), a GUI frame {frm} in the readout "
      f"(at most 40); no meter or allocator figure taken", 0 < blk <= 16 and 0 < frm <= 40
      and bytes(r.e.uc.mem_read(MON + 8, 16)) == bytes(16), (blk, frm))
r.set(1)
r.dirty()
r.poll()
check(f"On again: on that frame mon_vt is back, the text worked out from empty spans ({r.text()!r}: C--), a redraw "
      f"asked", r.e.r32(BARE) == mon_vt and r.text().startswith("C--%") and r.dirty() == 1, (r.text(),))
r.blocks(94, 380)
r.poll()
check(f"... and a span later the figures again ({r.text()!r})", r.text().startswith("C38%"), r.text())

# On: the readout as 2.6 - the same state, text and pixels as with no Monitoring entry at all (2.6's rig)
seq = [(94, 384, 450), (94, 1250, 0), (93, 384, -100), (1, 384, 1100), (300, 700, 300)]
outs = []
for mon_value in (None, 1, 7):
    rr = Rig(monitoring=mon_value)
    meter(rr, 100 * 380, 100)
    trace = []
    for k, ld, v in seq:
        rr.blocks(k, ld)
        rr.poll()
        rr.value(v)
        trace.append((bytes(rr.e.uc.mem_read(MON, 0x30)), rr.dirty(), rr.e.r32(BARE), rr.draw()))
    outs.append(trace)
check("On (the entry 1, or 7: any value but 0) runs as 2.6's rig with no entry: the readout's state, the redraws "
      "asked, the box's vtable and both passes' pixels at every step", outs[0] == outs[1] == outs[2])
idle = []
for mon_value in (None, 1):
    rr = Rig(monitoring=mon_value)
    rr.poll()
    rr.blocks(10, 380)
    idle.append(rr.count(lambda: rr.e.call("mon_frame", J3), B2LO, B2LO + len(B2)))
check(f"On: a GUI frame between updates {idle[1]} instructions in the readout with the entry at its place (at most 32: "
      f"2.6's 19 and the setting's read), {idle[0]} with none (under 30, test_monitor.py's ceiling)",
      0 < idle[1] <= 32 and 0 < idle[0] < 30, idle)
if SHOTS:
    def bar(px):
        full, part = px
        return bytes(part[i] or full[i] for i in range(20 * W))
    r.set(0)
    r.poll()
    r.value(450)
    png(os.path.join(SHOTS, "titlebar_on_off.png"), [bar(on_px), bar(r.draw()), bar(stock_box(450))], pal)
    info(f"pictures in {SHOTS}")

print(f"{fails} failed")
sys.exit(1 if fails else 0)
