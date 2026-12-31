"""The streamed preset writer (src/xml/savexml.c) against stock's (FUN_08096754), on this build's image.

Real firmware runs for both, in one emulator with the SDRAM heap mapped: the cell type table and the source / jack
name tables (static initializers 0x08094c64, 0x0808e4e8), the settings registry (FUN_0808c158, with our
registrations), the data block's constructors, the cell defaults FUN_08094a1c with the mod's hooks, the real preset
LOADER FUN_08096ad8 on a preset.xml (with the mod's hook in its walk of a store, chopmode.c lfo1_entry), and bank 2
(out/bank2.bin) unless a rig is said to have it ERASED: then its flash reads 0xff from before the registry is built, so
b2_present() and b2_live() both answer 0, as on a unit given BLACKBOX.bin alone. Then stock's writer and savexml each
write that same loaded project; f_open / f_write / f_close are stubbed to capture what they are given. CYBERBOX's skip
(j3_xml_default, j3_xml.c) is in bank 1 and asks nothing of bank 2: savexml leaves CYBERBOX's own settings at their
defaults out with bank 2 and without it. Runs said to have the skip OFF stub j3_xml_default's entry to answer 0
(savexml then writes every setting, as stock's writer does). Checked:
  - with the skip off the files are byte-identical to stock's, and so is every f_write fragment (savexml makes stock's
    printer calls in order): a real preset (SAVEXML_PRESET, optional), a synthetic heavy project made through the same
    loader, that heavy project with its data poked to reach every branch of the writer (repeated / unnamed / zero
    setting ids, a name two ids share, both string-valued settings, every event type, MIDI CC sources, entities,
    CYBERBOX settings repeated in a store), and a CYBERBOX project (below)
  - savexml leaves out CYBERBOX's own settings at their defaults (j3_xml.c), whatever b2_live() answers (the real
    one, 0 or 1: the same file):
    (a) its file is stock's less EXACTLY those attributes, on all four projects: on the <params> of a cell whose type
        is 3 (a pad) or 0x4c (an empty pad): color, name1-3, wtwave, wtpos, wtsweep, wtdecay, wtdetune, oscshape,
        oscwidth, oscsub, oscsync, oscfm, oscfmratio, wtunison; or 0x47 (a pattern layer): color, name1-3; an attribute whose value
        is that type's default as the defaults hooks give it (c). Nothing else: no stock or JOEBOX 2 setting (LFO 1 on a
        Sample pad, and on an empty Oscillator / Wavetable pad, which must write it all: the loader gives such a pad LFO
        1 only from the file), no other cell type, no value off the default even when it is another setting's default,
        0, or the default in its low 16 bits only (wtsweep="0", wtpos="9", wtsweep="66536" are written). The count
        taken out equals the stores' own count of such settings (a repeated id counted once, with the value set last);
        the CYBERBOX project has every one of the 17 both at and off its default.
    (b) the CYBERBOX project's two files (stock's and savexml's) loaded through the real loader FUN_08096ad8, each into
        a block whose every store value was scribbled first, give identical stores in all 715 cells (20 pads, 80
        pattern layers, 32 sections, 5 FX, song, seqmod, 576 assets), with no scribbled value left, equal to the
        project as it was before the save
    (c) the skip table agrees with the defaults hooks: FUN_08094a1c on a fresh cell of type 3, 0x4c and 0x47 (stock's
        defaults with chop_defaults, padcol_defaults / seq_defaults and name_defaults hooked in) holds each of the 17
        ids where it applies, added by the hook j3_xml.c names, at the value specified above; j3_xml_default(type, id,
        that default) = 1 and = 0 off it (default +1, -1, and +-0x10000 / +0x7fff0000, whose low 16 bits are the
        default's) for each; and it is 0 for every other setting in every cell type's defaults (ids 8 / 9 / 0xb in
        types 0x43 / 0x39 among them), for LFO 1 at stock's values on an empty pad (which holds none: as stock and
        JOEBOX 2) and for the 17 at their pad defaults on any type they do not apply to. The 17 xml names are the
        registry's, each held by one id only.
  - WITHOUT BANK 2 (erased): a project that uses none of CYBERBOX's settings (a fresh one, the heavy project) saves
    byte for byte as with bank 2 live, which is stock's file less the CYBERBOX attributes (none of their names is in
    it); and the CYBERBOX project, every setting at and off its default, loads to the same stores as with bank 2 live
    (every id registered either way: chopmode.c chop_register), its file is the one bank 2 live writes, and that file
    loaded with bank 2 live gives the project back, every value intact
  - heap: stock's save takes ~1 MB of the SDRAM heap for the sample preset, savexml none; with the heap capped at
    0xFC000 (where beta 2 hung) stock's writer reaches the allocator's `b .` and savexml writes the same file
  - error paths as FUN_08097148: no FIL -> 0; f_open fails -> 0, the message, nothing written or closed; f_write
    failing -> 1 and the rest still attempted, as stock does: with the skip off (the writes attempted compare byte for
    byte with stock's) and with the skip on, bank 2 live and erased (the result, opens, closes and messages compare)
  - watchdog: stock never stamps the disk task's word during the write; savexml stamps it at every element
  - the five call sites now call savexml, and nothing in the image calls FUN_08096754 any more
Without SAVEXML_PRESET the 'sample preset' IS the heavy project: it is loaded and written once, and the heavy
project's checks read those runs.
NOT checked: a preset.xml from a unit unless SAVEXML_PRESET names one; the settings file (FUN_0808fb84, which savexml
does not write); b2_live() itself (test_cpu.py).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import struct

from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_SP

from emu import Emu, RET, STACK, ARGS, BASE

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
PRESET = os.environ.get("SAVEXML_PRESET", "")       # a real preset.xml; unset = the synthetic projects only
STOCK_WRITER = 0x08096754
# CYBERBOX builds put the mod's own code where the stock writer and its three helpers were (src/link/cave.ld.in DEAD1 /
# DEAD2: nothing else reaches them, test_deadcode.py). The reference run below puts stock's bytes back for its call.
STOCK_FW = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
DEAD = ((0x08095328, 0x5E8), (0x08096754, 0x380))   # DEAD1: 0x388 until 12-22 (test_room.py)
DEAD += tuple((int(f[1], 16), int(f[2], 16)) for f in map(str.split, open("src/link/dead.list"))
              if f and f[0].startswith("dead"))   # ... and the smaller pieces: the writer calls two of them
# ... and stock's own call where a patch now calls code of ours (the EQ record's defaults -> eqx_thunk.S)
STOCK_CALLS = ((0x080946D8, 4),)
SITES = (0x08091968, 0x080921F2, 0x08092290, 0x08092750, 0x08092E14)
TOP, LOW, HEAD = 0x24000088, 0x2400008C, 0x24002E7C      # the SDRAM heap: top (grows down), the permanent side
DATA, FIL, PATH, BUF = 0x24038000, 0x24053000, 0x24053100, 0x24054000
FILPTR = 0x24020084
WDG = 0x2400A584                                         # stamp A (disk task), stamp B, the supervisor's counter
F_OPEN, F_READ, F_WRITE, F_CLOSE, PRINTF, STAMP = 0x08086534, 0x08086866, 0x08086A06, 0x08086D76, 0x08043DE4, 0x080469C4
CAP_BETA2 = 0xFC000
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


class Rig:
    def __init__(self, heap=0x3000000, nob2=False):
        e = self.e = Emu(IMAGE, "out/cave.elf")
        if nob2:
            e.uc.mem_write(0x08100000, b"\xff" * 0xE0000)  # bank 2 erased, before anything asks (the registry too)
        e.uc.mem_map(0xC0000000, 0x4000000)                 # SDRAM
        e.uc.mem_map(0x2001D000, 0x3000)                    # DTCM's top: an EQ record's reset clears eqx.h's block
        e.uc.mem_map(0x38800000, 0x1000)                    # backup SRAM (our hooks keep state there)
        e.uc.mem_map(0x58024000, 0x1000)                    # RCC / PWR: bkp_enable
        img = open(IMAGE, "rb").read()
        e.uc.mem_write(0x24000000, img[0x080F1D80 - BASE:0x080F1E78 - BASE])   # stock's .data image
        e.w32(FILPTR, FIL)
        e.uc.mem_write(PATH, b"preset.xml\0")
        self.heap = heap
        self.xml, self.pos = b"", 0
        self.open_result, self.write_fail_from = 0, None
        self.crash = False
        self.low = 0xC4000000
        self.reset_log()

        def f_open():
            self.opens.append(e.cstr(e.arg(1)))
            self.pos = 0
            e.w32(e.arg(0) + 0x10, len(self.xml))           # obj.objsize, as the reader takes it
            e.ret(self.open_result)
        e.stubs[F_OPEN] = f_open

        def f_read():
            n = min(e.arg(2), len(self.xml) - self.pos)
            e.uc.mem_write(e.arg(1), self.xml[self.pos:self.pos + n])
            self.pos += n
            e.w32(e.arg(3), n)
            e.ret(0)
        e.stubs[F_READ] = f_read

        def f_write():
            n = e.arg(2)
            self.frags.append(bytes(e.uc.mem_read(e.arg(1), n)))
            self.given += n
            if self.write_fail_from is not None and len(self.frags) > self.write_fail_from:
                e.w32(e.arg(3), 0)
                e.ret(1)                                    # FR_DISK_ERR
            else:
                e.w32(e.arg(3), n)
                e.ret(0)
        e.stubs[F_WRITE] = f_write

        def f_close():
            self.closes += 1
            e.ret(0)
        e.stubs[F_CLOSE] = f_close

        def printf():
            fmt = bytes(e.uc.mem_read(e.arg(0), 64)).split(b"\0")[0].decode("latin1")
            arg = bytes(e.uc.mem_read(e.arg(1), 64)).split(b"\0")[0].decode("latin1") if "%s" in fmt else e.arg(1)
            self.printfs.append((fmt, arg))
        e.stubs[PRINTF] = printf                            # observed; stock's own (empty) body still runs

        def stamp():
            if e.arg(0) == WDG:
                self.stamps.append(self.given)              # the bytes given to f_write so far
        e.stubs[STAMP] = stamp

        def crash():
            self.crash = True
            e.uc.emu_stop()
        e.stubs[0x0808A37C] = crash                         # "No more extended memory": stock's `b .`

        def track():
            self.low = min(self.low, e.r32(TOP) & 0xFFFFFFFF)
        e.stubs[0x0804444E] = track                         # malloc's success return

        self.live, self.skip = None, True

        def b2_live():
            if self.live is not None:                       # forced; None = the real b2_live runs
                e.ret(self.live)
        e.stubs[e.sym["b2_live"]] = b2_live

        def j3_skip():
            if not self.skip:                               # the skip off: every setting written
                e.ret(0)
        e.stubs[e.sym["j3_xml_default"]] = j3_skip
        self.boot()

    def reset_log(self):
        self.opens, self.frags, self.closes, self.printfs, self.stamps, self.given = [], [], 0, [], [], 0

    def call(self, fn, *args):
        e = self.e
        for i, v in enumerate(args):
            e.uc.reg_write(ARGS[i], v & 0xFFFFFFFF)
        e.uc.reg_write(UC_ARM_REG_SP, STACK)
        e.uc.reg_write(UC_ARM_REG_LR, RET | 1)
        self.crash = False
        e.uc.emu_start(fn | 1, RET, count=3_000_000_000)
        if self.crash:
            return "CRASH"
        assert e.uc.reg_read(UC_ARM_REG_PC) == RET, hex(e.uc.reg_read(UC_ARM_REG_PC))
        return e.uc.reg_read(UC_ARM_REG_R0)

    def boot(self):
        e = self.e
        e.w32(TOP, 0xC4000000)
        e.w32(LOW, 0xC0000000)
        e.w32(HEAD, 0)
        self.call(0x08094C64)                               # cell types (name <-> code)
        self.call(0x0808E4E8)                               # modulation source + jack names
        e.uc.mem_write(0x24030000, bytes(0x100))
        self.call(0x0808C158, 0x24030000)                   # the settings registry (and our registrations)
        e.uc.mem_write(DATA, bytes(0x7400))                 # the data block, as FUN_08070bf4 makes it
        self.call(0x08090298, DATA)
        self.call(0x0808FD30, DATA)
        e.w32(LOW, 0xC4000000 - self.heap)                  # what is left between the permanent side and the top
        e.w32(TOP, 0xC4000000)
        e.w32(HEAD, 0)

    def load(self, xml):
        self.xml = xml
        return self.call(0x08096AD8, PATH, BUF, 0x1000, DATA)

    def save(self, fn, live=None, skip=True):
        """-> (result, file bytes, heap bytes taken at the deepest point, stack bytes used); live: what b2_live()
        answers during the write (None: the real one); skip=False: j3_xml_default answers 0 (every setting written)"""
        self.live, self.skip = live, skip
        try:
            if fn != STOCK_WRITER:
                return self._save(fn)
            e = self.e
            kept = [bytes(e.uc.mem_read(a, n)) for a, n in DEAD + STOCK_CALLS]
            for a, n in DEAD + STOCK_CALLS:
                e.uc.mem_write(a, STOCK_FW[a - BASE:a - BASE + n])
                e.uc.ctl_remove_cache(a, a + n)              # code of ours already ran there (eqx_thunk.S): no stale blocks
            try:
                return self._save(fn)
            finally:
                for (a, n), b in zip(DEAD + STOCK_CALLS, kept):
                    e.uc.mem_write(a, b)
                    e.uc.ctl_remove_cache(a, a + n)
        finally:
            self.live, self.skip = None, True

    def _save(self, fn):
        e = self.e
        self.reset_log()
        top = e.r32(TOP) & 0xFFFFFFFF
        self.low = top
        e.uc.mem_write(STACK - 0x2000, b"\xA5" * 0x2000)    # paint the stack to see how deep it went
        r = self.call(fn, PATH, BUF, 0x1000, DATA)
        paint = bytes(e.uc.mem_read(STACK - 0x2000, 0x2000))
        used = 0x2000 - next(i for i, b in enumerate(paint) if b != 0xA5)
        return r, b"".join(self.frags), top - self.low, used


def calls_to(img, target):
    """Every Thumb BL in the image that lands on target."""
    out = []
    for at in range(BASE, BASE + len(img) - 4, 2):
        h1, h2 = struct.unpack_from("<HH", img, at - BASE)
        if h1 >> 11 != 0x1E or h2 >> 14 != 3 or not h2 & 0x1000:
            continue
        s = (h1 >> 10) & 1
        off = (s << 24) | ((~((h2 >> 13) & 1 ^ s) & 1) << 23) | ((~((h2 >> 11) & 1 ^ s) & 1) << 22) \
            | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
        if s:
            off -= 1 << 25
        if at + 4 + off == target:
            out.append(at)
    return out


# ---------------------------------------------------------------------------------------------- a heavy project
ENT = "&<>\"'"


def heavy_xml():
    """Everything the loader takes, near its limits: 20 pads with 128 slices and 12 modulation slots each (CC sources
    among them), long file names full of entities, 80 layers + 32 sections of events of every type, all 576 assets."""
    srcs = ["velocity", "midivol", "midipan", "env1", "lfo1", "lfo2", "key", "modwheel", "pitchbend", "seq1", "macrox"]
    dests = ["gaindb", "panpos", "pitch", "dualfilcutoff", "res", "samstart", "fx1send", "fx2send", "envattack",
             "envrel", "lforate", "grainsizeperc"]
    o = ['<?xml version="1.0" encoding="UTF-8"?>', "<document>", '<session version="2">']

    def q(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;")
    for col in range(5):
        for row in range(4):
            n = col * 4 + row
            fname = ("\\Kits\\%s Pad %02d %s été " % (ENT, n, ENT) + "x" * 200)[:250]
            o.append(f'<cell row="{row}" column="{col}" layer="0" filename="{q(fname)}" type="{"sample" if n % 3 else "samtempl"}">')
            o.append(f'<params gaindb="{n * 37 - 300}" pitch="{-n}" samtrigtype="{n % 3}" outputbus="{n % 6}" quantsize="{n % 9}"/>')
            for k in range(12):
                if k % 4 == 3:
                    o.append(f'<modsource dest="{dests[k]}" src="midicc" mchan="{(n + k) % 16}" ccnum="{(n * 7 + k) % 128}" slot="{k % 4}" amount="{(k - 6) * 151}"/>')
                else:
                    o.append(f'<modsource dest="{dests[k]}" src="{srcs[(n + k) % len(srcs)]}" slot="{k % 4}" amount="{(k - 6) * 77}"/>')
            o.append("<slices>" + "".join(f'<slice pos="{i * 4567 + n}"/>' for i in range(128)) + "</slices>")
            o.append("</cell>")

    def events(n, seed):
        ev = []
        for i in range(n):
            step = (i * 3 + seed) % 256
            k = (i + seed) % 6
            chan = "" if i % 4 == 0 else f' chan="{(i * 37 + seed) % 300}"'
            if k == 0:
                ev.append(f'<seqevent step="{step}"{chan} type="note" strtks="{step * 960 + i % 17}" pitch="{(i * 5) % 128}" lencount="{i % 5}" lentks="{(i % 5) * 960 + i % 3}" velocity="{(i * 11) % 128}" cond="{(i * 13) % 135}"/>')
            elif k == 1:
                ev.append(f'<seqevent step="{step}"{chan} type="note" strtks="{step * 960}" pitch="{i % 128}" lentks="{240 * (i % 3 + 1)}"/>')
            elif k == 2:
                ev.append(f'<seqevent step="{step}"{chan} type="auto" value="{i * 1001 - 50000}" value2="{-i * 7}" lencount="{i % 4}"/>')
            elif k == 3:
                ev.append(f'<seqevent step="{step}"{chan} type="xyvalue" value="{i * 13 - 400}" value2="{i * 17}"/>')
            elif k == 4:
                ev.append(f'<seqevent step="{step}"{chan} type="steplen" value="{i % 9}"/>')
            else:
                ev.append(f'<seqevent step="{step}"{chan} type="sceneitem" silayer="{i % 4}" cond="{i % 3}"/>')
        return "".join(ev)
    for col in range(5):
        for row in range(4):
            for sub in range(4):
                s = (col * 4 + row) * 4 + sub
                o.append(f'<cell row="{row}" column="{col}" layer="1" seqsublayer="{sub}" name="{q(f"Seq {ENT} {s}")}" type="noteseq">')
                o.append("<params/>")
                o.append(f'<modsource dest="gaindb" src="lfo{s % 3 + 1}" slot="0" amount="{s * 10}"/>')
                o.append(f"<sequence>{events(48 + s % 40, s)}</sequence></cell>")
    for i in range(32):
        o.append(f'<cell row="{i}" column="0" layer="2" seqsublayer="0" name="{q(f"Part {ENT} {i}")}" type="section"><params/>'
                 f"<sequence>{events(40, i + 1000)}</sequence></cell>")
    for i, t in enumerate(("delay", "reverb", "eq", "null", "null")):
        o.append(f'<cell row="{i}" layer="3" type="{t}"><params/></cell>')
    for i in range(0x240):
        o.append(f'<cell row="{i}" filename="{q(f"Multi {ENT} {i:03d}.wav")}" type="asset"><params/></cell>')
    o.append('<cell type="song"><params globtempo="1234" swing="57"/></cell>')
    o += ["</session>", "</document>"]
    return "\n".join(o).encode()


POKED_NOTES = []                 # the note events poke() wrote (their +0x14 left 0)


def poke(r):
    """Reach the writer's branches that a loaded project rarely does, by editing the loaded data directly."""
    e = r.e
    reg = e.r32(0x2401F4FC) & 0xFFFFFFFF

    names = [e.cstr(e.r32(reg + i * 0x1C + 0x18) & 0xFFFFFFFF) if e.r16(reg + i * 0x1C) else None for i in range(500)]
    same = [(a, b) for a in range(500) for b in range(a + 1, 500) if names[a] and names[a] == names[b]]

    def store(cell, entries):
        cap = e.r16(cell + 0xC)
        assert len(entries) <= cap, (len(entries), cap)
        en = e.r32(cell + 4) & 0xFFFFFFFF
        for i, (pid, v) in enumerate(entries):
            e.uc.mem_write(en + i * 8, struct.pack("<HHi", pid, 0, v))
        e.uc.mem_write(cell + 0xA, struct.pack("<H", len(entries)))

    def entries(cell):
        en, n = e.r32(cell + 4) & 0xFFFFFFFF, e.r16(cell + 0xA)
        return [struct.unpack("<HHi", bytes(e.uc.mem_read(en + i * 8, 8)))[::2] for i in range(n)]
    pad0, pad1, pad2 = DATA, DATA + 0xF0, DATA + 0x1E0
    a, b = same[0]
    c, d = same[1]
    base = entries(pad0)[:40]
    # a repeated id (one attribute: first place, last value), two ids sharing one name, an id with no name,
    # an id past the registry, a negative and the most negative value
    store(pad0, base[:5] + [(a, 11), (base[1][0], -2147483648), (b, 22), (499, 5), (600, 6), (c, -7)]
          + base[5:20] + [(d, 99), (a, 33), (base[3][0], -1)] + base[20:])
    # the two string-valued settings: names that resolve, codes that do not, and a repeat of each - the first 0xF9 one
    # that does not (it sets nothing, so the name is first set by the next one: savexml.c's scan asks entry() too)
    store(pad1, [(0xF9, 200), (0xF8, 0), (0xF9, 3), (0xF8, 1)] + entries(pad1)[:30] + [(0xF9, 200), (0xF8, 7), (0xF9, 9)])
    # the store ends at the first id 0, even before its count
    ent = entries(pad2)
    store(pad2, (ent[:10] + [(0, 5)] + ent[10:])[:e.r16(pad2 + 0xC)])   # (a full store: its last entry goes)
    # CYBERBOX's settings repeated in a store: the attribute sits at the first place with the value set last, and that
    # last value decides whether it is left out. An empty pad (0x4c) ...
    pad3, pad4 = DATA + 0x2D0, DATA + 0x30
    assert (e.r8(pad3 + 8), e.r8(pad4 + 8)) == (0x4C, 3), (e.r8(pad3 + 8), e.r8(pad4 + 8))
    ent = entries(pad3)
    at = {pid: k for k, (pid, _) in enumerate(ent)}
    ent[2] = (0x193, 0)                 # wtsweep 0, then its own entry's 1000 (the default): one attribute, left out
    ent[3] = (0x163, 9)                 # wtdecay 9 (the default), then 0: one attribute, "0", written at place 3
    ent[at[0x163]] = (0x163, 0)
    ent[4] = (9, 7)                     # lforate 7, then 100 (a Sample pad's default): LFO 1 is never left out,
    ent[5] = (9, 100)                   # "100" written at place 4
    ent[at[0x181]] = (0x181, 5)         # color 5: written
    store(pad3, ent)
    # ... and a Sample pad (3), where LFO 1 is stock's: lforate 7, then 100 (the same value) is written
    ent = entries(pad4)
    ent[2] = (9, 7)
    ent[3] = (0x18B, 3)                 # wtwave 3, then its own entry's 0 (the default): left out
    store(pad4, ent)
    # events: every type byte the switch knows and some it does not, extremes of every field
    seq = DATA + 0x3C0
    lst = seq + 0x18
    hdl, cnt = e.r32(lst) & 0xFFFFFFFF, e.r32(lst + 4)
    pool = e.r32(e.r32(lst + 0x10) & 0xFFFFFFFF) & 0xFFFFFFFF
    kinds = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 255]
    POKED_NOTES.clear()
    for i in range(min(cnt, 48)):
        slot = e.r16(hdl + i * 2) & 0x3FFF
        note = kinds[i % len(kinds)] == 1
        # a note's last word (+0x14) is a ratchet's hit count since CYBER2.6 (ratchet.h), which savexml writes as
        # value2 and stock's writer drops: 0 on the notes here, where stock's writer is the oracle; poked below
        ev = struct.pack("<BBHIIIHHHH", kinds[i % len(kinds)], (0, 1, 134, 255)[i % 4], (0, 1, 0xFFFF, 300)[i % 4],
                         (0, 959, 960, 0xFFFFFFFF, 0x80000000)[i % 5], (0, 959, 960, 0xFFFFFFFF, 0x7FFFFFFF)[i % 5],
                         0xDEADBEEF, (0, 127, 0xFFFF)[i % 3], (0, 1, 0x8000, 0xFFFF)[i % 4],
                         0 if note else (0, 0xFFFF)[i % 2], 0 if note else (0, 3, 0xFFFF)[i % 3])
        e.uc.mem_write(pool + slot * 0x18, ev)
        if note:
            POKED_NOTES.append(pool + slot * 0x18)
    # modulation: sources with the CC bit and stray high bits, codes with no name, extremes of slot and amount
    for cell in (pad0, DATA + 0x1780):
        ml, mn = e.r32(cell + 0x10) & 0xFFFFFFFF, e.r16(cell + 0x14)
        for i in range(mn):
            e.uc.mem_write(ml + i * 12, struct.pack("<iHHhH", (-2147483648, -1, 0, 2147483647)[i % 4],
                                                    (0x8000, 0xFFFF, 0x1F, 0x77, 0, 0x8ABC)[i % 6],
                                                    (0, 7, 499, 600, 0xFFFF)[i % 5], (-32768, -1, 0, 32767)[i % 4], 0))
    # a sequence without a name (stock skips the attribute)
    return len(same), same[:2]


# ------------------------------------------------------------------------------------------- CYBERBOX's settings
# What savexml leaves out (j3_xml.c), as specified: id -> its default, and the cell types each applies to (3 = a pad,
# 0x4c = an empty pad, 0x47 = a pattern layer). The strip takes the defaults from the hooks themselves (FUN_08094a1c,
# check (c)), and (c) holds them to these.
J3 = {0x181: 0, 0x185: 0, 0x187: 0, 0x18A: 0,                          # Color, the name: pads and sequences
      0x195: 0,                                                         # EUCLID (2.5): sequences
      0x18B: 0, 0x192: 0, 0x193: 1000, 0x163: 9, 0x165: 0,             # Wavetable: pads
      0x13D: 0, 0x13E: 50, 0x13F: 0, 0x140: 0, 0x141: 0, 0x142: 1,     # Oscillator: pads
      0x164: 0}                                                         # Wavetable's Unison: pads
J3_NAMES = {0x181: "color", 0x185: "name1", 0x187: "name2", 0x18A: "name3", 0x195: "euclid", 0x18B: "wtwave", 0x192: "wtpos",
            0x193: "wtsweep", 0x163: "wtdecay", 0x165: "wtdetune", 0x13D: "oscshape", 0x13E: "oscwidth", 0x13F: "oscsub",
            0x140: "oscsync", 0x141: "oscfm", 0x142: "oscfmratio", 0x164: "wtunison"}
PAD_J3 = [i for i in J3 if i != 0x195]                              # a pad's store never holds 0x195
APPLIES = {3: PAD_J3, 0x4C: PAD_J3, 0x47: list(J3)[:5]}
HOOK = {**dict.fromkeys((0x18B, 0x192, 0x193, 0x163, 0x165, 0x13D, 0x13E, 0x13F, 0x140, 0x141, 0x142, 0x164),
                         "chop_defaults"),
        0x181: "padcol_defaults", **dict.fromkeys((0x185, 0x187, 0x18A), "name_defaults"), 0x195: "seq_defaults"}
# LFO 1 (stock's settings, a Sample pad's): written whatever its value, on an empty Oscillator / Wavetable pad too
LFO1 = {8: 0, 9: 100, 0xA: 0, 0xB: 1000, 0xC: 0, 0xD: 0}
LFO1_NAMES = {8: "lfowave", 9: "lforate", 0xA: "lforatebeatsync", 0xB: "lfoamount", 0xC: "lfobeatsync", 0xD: "lfokeytrig"}
LFO1_ON_EMPTY = rb'type="samtempl">\s*<params[^>]* (' + "|".join(LFO1_NAMES.values()).encode() + rb')="'   # (not lfo2*)
PADS = [DATA + col * 0x30 + row * 0xF0 for col in range(5) for row in range(4)]
LAYERS = [DATA + 0x3C0 + col * 0xB0 + row * 0x370 + sub * 0x2C for col in range(5) for row in range(4) for sub in range(4)]
CELLS = PADS + LAYERS + [DATA + 0x1180 + i * 0x30 for i in range(32)] + [DATA + 0x1780 + i * 0x18 for i in range(5)] \
    + [DATA + 0x17F8, DATA + 0x1808] + [DATA + 0x1838 + i * 0x28 for i in range(0x240)]
CELL_TYPES, REGISTRY = 0x2401FCAC, 0x2401F4FC
STORE_ADD, DEFAULTS = 0x08093EF6, 0x08094A1C
FRESH, TYPEBYTE = 0x24070000, 0x2406F000
SCRIBBLE = 0x5A5A0000


def store(e, cell):
    """a cell's settings store: (type, count, the entries' bytes up to the count)"""
    en, typ, cnt = struct.unpack("<IBxH", bytes(e.uc.mem_read(cell + 4, 8)))
    return typ, cnt, bytes(e.uc.mem_read(en, cnt * 8)) if en and cnt else b""


def entries_of(raw):
    return [struct.unpack_from("<Hxxi", raw, i * 8) for i in range(len(raw) // 8)]


def snap(e):
    return [store(e, c) for c in CELLS]


def scribble(e):
    """every value of every store of the block to SCRIBBLE + its index: what a load must not leave"""
    for c in CELLS:
        en, cnt = e.r32(c + 4) & 0xFFFFFFFF, e.r16(c + 0xA)
        if en and cnt:
            raw = bytearray(e.uc.mem_read(en, cnt * 8))
            for i in range(cnt):
                struct.pack_into("<i", raw, i * 8 + 4, SCRIBBLE + i)
            e.uc.mem_write(en, bytes(raw))


def defaults_of(r, t):
    """FUN_08094a1c on a fresh cell of type t (stock's defaults with the mod's hooks): [(id, value)]"""
    r.e.uc.mem_write(FRESH, bytes(0x40))
    r.e.uc.mem_write(TYPEBYTE, bytes([t]))
    r.call(DEFAULTS, FRESH, TYPEBYTE)
    return entries_of(store(r.e, FRESH)[2])


def held(e, dflt):
    """how many CYBERBOX settings the pads and pattern layers hold at their type's default (what savexml should leave
    out) and off it (what it should write), walked as FUN_080947ec walks a store (to the count or the first id 0; a
    repeated id once, with its last value)"""
    at = off = 0
    for c in PADS + LAYERS:
        typ, cnt, raw = store(e, c)
        last = {}
        for pid, v in entries_of(raw):
            if not pid:
                break
            last[pid] = v
        for i in APPLIES.get(typ, ()):
            if i in last:
                at += last[i] == dflt[typ][i]
                off += last[i] != dflt[typ][i]
    return at, off


def strip(xml, dflt, code):
    """stock's file less CYBERBOX's attributes at their defaults, by the spec: on the <params> of a cell whose type
    attribute is 3 / 0x4c / 0x47 (code: name -> type), an attribute naming one of that type's ids (APPLIES) whose value
    is the type's default for it (dflt: the hooks'). -> (that file, (attributes taken out, such attributes kept))"""
    by_name = {J3_NAMES[i].encode(): i for i in J3}
    out, n, typ = [], [0, 0], None

    def drop(m):
        i = by_name.get(m.group(1))
        if i not in APPLIES.get(typ, ()):
            return m.group(0)
        at = m.group(2) == str(dflt[typ][i]).encode()
        n[not at] += 1
        return b"" if at else m.group(0)
    for line in xml.split(b"\n"):
        s = line.lstrip()
        if s.startswith(b"<cell "):
            m = re.search(rb' type="([^"]*)"', s)
            typ = code.get(m.group(1)) if m else None
        elif s.startswith(b"<params"):
            line = re.sub(rb' ([A-Za-z0-9_]+)="([^"]*)"', drop, line)
        out.append(line)
    return b"\n".join(out), tuple(n)


def where(a, b):
    """the first byte where two files part, with some context"""
    k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return k, a[max(0, k - 80):k + 80], b[max(0, k - 80):k + 80]


def params_of(xml, cell_prefix):
    """the <params> line of the cell element starting with cell_prefix"""
    lines = xml.split(b"\n")
    k = next(k for k, l in enumerate(lines) if l.lstrip().startswith(cell_prefix))
    return lines[k + 1]


def j3_project():
    """CYBERBOX's settings at their defaults and off them, made through the loader: 20 pads, empty (0x4c) and Sample (3)
    in turn, 80 pattern layers, 4 sections, the FX and the song. Pads 0-1 and the layers of pads 0-1 keep every default;
    elsewhere setting k of cell n is, in turn, its default, +1, 0, 9, 100, 1000, -1, its default -1 or its default
    + 0x10000: so each is at its default and off it, at 0 and at the others' defaults (wtsweep="0", wtpos="9",
    lforate="1000" ...), and at a value whose low 16 bits ARE the default (a 32-bit setting - a name word holds four
    characters - read through 16 bits would pass for its default). LFO 1's six are on every pad the same way: a Sample
    pad's are stock's; an empty pad keeps them only if the file makes it an Oscillator / Wavetable pad (oscshape off 0,
    or wtwave above 0: one of 0 or below is a kept table, not the mode; chopmode.c lfo1_entry), as stock and JOEBOX 2
    give an empty pad none."""
    def value(i, n, k):
        d = {**J3, **LFO1}[i]
        return d if n < 2 else (d, d + 1, 0, 9, 100, 1000, -1, d - 1, d + 0x10000)[k % 9]
    o = ['<?xml version="1.0" encoding="UTF-8"?>', "<document>", '<session version="2">']
    for n in range(20):
        col, row = divmod(n, 4)
        typ, fname = ("sample", f"\\J3\\pad {n:02d}.wav") if n % 2 else ("samtempl", "")
        nm = {**J3_NAMES, **LFO1_NAMES}
        attrs = "".join(f' {nm[i]}="{value(i, n, n // 2 + k)}"' for k, i in enumerate(PAD_J3 + list(LFO1)))
        o.append(f'<cell row="{row}" column="{col}" layer="0" filename="{fname}" type="{typ}">'
                 f'<params gaindb="{-10 * n}"{attrs}/><slices/></cell>')
    for s in range(80):
        col, row, sub = s // 16, s // 4 % 4, s % 4
        attrs = "".join(f' {J3_NAMES[i]}="{value(i, s // 4, s // 4 + sub + k)}"' for k, i in enumerate(APPLIES[0x47]))
        o.append(f'<cell row="{row}" column="{col}" layer="1" seqsublayer="{sub}" type="noteseq">'
                 f'<params{attrs}/><sequence/></cell>')
    for i in range(4):
        o.append(f'<cell row="{i}" column="0" layer="2" seqsublayer="0" name="Part {i}" type="section">'
                 f'<params sectionrepeats="{i + 2}"/><sequence/></cell>')
    for i, t in enumerate(("delay", "reverb", "eq")):
        o.append(f'<cell row="{i}" layer="3" type="{t}"><params/></cell>')
    o.append('<cell type="song"><params globtempo="1200"/></cell>')
    o += ["</session>", "</document>"]
    return "\n".join(o).encode()


# --------------------------------------------------------------------------------------------------- the suites
img = open(IMAGE, "rb").read()
r = Rig()
SAVEXML, J3_DEFAULT = r.e.sym["savexml"], r.e.sym["j3_xml_default"]
to_us = calls_to(img, SAVEXML)
check("the five call sites of stock's preset writer now call savexml, and nothing else does",
      sorted(to_us) == sorted(SITES), [hex(a) for a in to_us])
# (its address now holds code of ours, DEAD2, whose own calls inside the two reused ranges are ours: not counted)
outside = [a for a in calls_to(img, STOCK_WRITER) if not any(lo <= a < lo + n for lo, n in DEAD)]
check("nothing in the image calls FUN_08096754 any more (but our own code where it was)", outside == [], [hex(a) for a in outside])

# ---- (c) the skip table against the defaults hooks (on this first rig, which loads nothing after)
rc = r
ec = rc.e
types = {}
for k in range(0x52):
    code, name = struct.unpack("<BxxxI", bytes(ec.uc.mem_read(CELL_TYPES + k * 12, 8)))
    if name:
        types[code] = ec.cstr(name)
CODE = {v.encode(): k for k, v in types.items()}
reg = ec.r32(REGISTRY) & 0xFFFFFFFF
names = {i: ec.cstr(ec.r32(reg + i * 0x1C + 0x18) & 0xFFFFFFFF) for i in range(500) if ec.r16(reg + i * 0x1C)}
holders = {i: [k for k, v in names.items() if v == names.get(i)] for i in J3}
check("the 17 CYBERBOX settings' xml names are the registry's, each held by that id alone (the loader sets every id "
      "of a name); cell types 3 / 0x4c / 0x47 are \"sample\" / \"samtempl\" / \"noteseq\"",
      all(names.get(i) == J3_NAMES[i] and holders[i] == [i] for i in J3)
      and (types.get(3), types.get(0x4C), types.get(0x47)) == ("sample", "samtempl", "noteseq"),
      ({hex(i): (names.get(i), holders[i]) for i in J3}, types.get(3), types.get(0x4C), types.get(0x47)))
hooks = {n: ec.sym[n] for n in ("chop_defaults", "padcol_defaults", "seq_defaults", "name_defaults")}
addrs = sorted(set(ec.sym.values()))


def made_by(lr):
    """the hook a store_add returns into, else the address"""
    for n, a in hooks.items():
        if a <= lr < next(x for x in addrs if x > a):
            return n
    return hex(lr)


adds = []
ec.stubs[STORE_ADD] = lambda: adds.append((ec.arg(1) & 0xFFFF, ec.uc.reg_read(UC_ARM_REG_LR) & ~1))
dflt, by = {}, {}
for t in sorted(types):
    adds.clear()
    dflt[t] = dict(defaults_of(rc, t))
    by[t] = {pid: made_by(lr) for pid, lr in adds}
del ec.stubs[STORE_ADD]                                # (the hook stays, idle)


def j3(t, i, v):
    return rc.call(J3_DEFAULT, t, i, v)


OFF = (1, -1, 0x10000, -0x10000, 0x7FFF0000)     # off the default: next to it, and equal in the low 16 bits only
for t in (3, 0x4C, 0x47):
    bad = []
    for i in APPLIES[t]:
        v = dflt[t].get(i)
        got = (v, by[t].get(i)) + ((j3(t, i, v),) + tuple(j3(t, i, v + o) for o in OFF) if v is not None else ())
        if got != (J3[i], HOOK[i], 1) + (0,) * len(OFF):
            bad.append((hex(i), got))
    check(f"(c) type {t:#x} ({types[t]}): its defaults (FUN_08094a1c) hold the {len(APPLIES[t])} CYBERBOX settings at "
          f"{', '.join(f'{J3_NAMES[i]} {J3[i]}' for i in APPLIES[t])}, each added by its hook "
          f"({'/'.join(sorted({HOOK[i] for i in APPLIES[t]}))}); j3_xml_default(type, id, default) = 1, "
          f"(default + 1 / -1 / +-0x10000 / +0x7fff0000) = 0", not bad, bad)
bad, n = [], 0
for t, d in dflt.items():
    for i, v in d.items():
        if i not in APPLIES.get(t, ()):
            n += 1
            if j3(t, i, v):
                bad.append((hex(t), hex(i), v))
    for i in J3:
        if i not in APPLIES.get(t, ()) and j3(t, i, J3[i]) and not (i == 0x195 and t in (3, 0x4C)):
            bad.append((hex(t), hex(i), J3[i]))      # (0x195 on a pad: in j3_xml.c's pad range, never in a pad's store)
check(f"(c) j3_xml_default is 0 for the {n} other settings at their defaults in all {len(dflt)} cell types' defaults "
      f"(stock's and JOEBOX 2's; LFO 1 of a Sample pad {[dflt[3].get(i) for i in range(8, 0xE)]}; lfo 0x43's "
      f"8 / 9 / 0xb = {[dflt[0x43].get(i) for i in (8, 9, 0xB)]}, flangerdist 0x39's 9 = {dflt[0x39].get(9)}), and for "
      f"the 17 at their pad defaults on every type they do not apply to",
      not bad and n > 0 and dflt[0x43].get(0xB) == 1000 and dflt[3].get(9) == 100, bad[:8])
lfo_bad = [(hex(t), hex(i)) for t in (3, 0x4C) for i, v in LFO1.items() if j3(t, i, v)]
check(f"(c) LFO 1 is never left out: an empty pad's defaults hold none of it (ids 8..0xd: "
      f"{sorted(hex(i) for i in dflt[0x4C] if 8 <= i <= 0xD)}, as stock and JOEBOX 2), and j3_xml_default is 0 for each of "
      f"its six at stock's values on a pad and on an empty pad (an empty Oscillator / Wavetable pad writes all six, or "
      f"the loader would not give them back)",
      not lfo_bad and not any(8 <= i <= 0xD for i in dflt[0x4C]) and [dflt[3].get(i) for i in LFO1] == list(LFO1.values()),
      (lfo_bad, sorted(dflt[0x4C])))

# ---- the sample preset (without SAVEXML_PRESET: the heavy project)
if PRESET:
    xml = open(PRESET, "rb").read()
    r = Rig()
else:                                                   # no real preset given: the synthetic heavy project stands in
    print("(SAVEXML_PRESET unset: the 'sample preset' checks run on the synthetic heavy project, which the heavy project's "
          "checks then read; the 0xFC000 cap check is skipped)")
    xml = heavy_xml()
    r = Rig(heap=0x2000000)
loaded = r.load(xml) == 1
check("the sample preset loads", loaded)
check("bank 2 is live in this rig: b2_live() answers 1 unforced (the runs not forced are savexml as the unit runs it)",
      r.call(r.e.sym["b2_live"]) == 1)
r.e.w32(WDG, 0)
r.e.w32(WDG + 8, 0x1234)
new = r.save(SAVEXML)
nfr, nst = list(r.frags), list(r.stamps)
wdg = (r.e.r32(WDG), r.e.r32(WDG + 4))
forced = [r.save(SAVEXML, live=v)[:2] for v in (0, 1)]
zero = r.save(SAVEXML, skip=False)
zfr = list(r.frags)
old = r.save(STOCK_WRITER)
ofr, ost = list(r.frags), list(r.stamps)
check(f"sample preset, the skip off: savexml's preset.xml is stock's, byte for byte ({len(zero[1])} bytes, "
      f"{zero[1].count(b'<modsource')} modsources, {zero[1].count(b'<seqevent')} events)",
      zero[0] == old[0] == 1 and zero[1] == old[1] and len(zero[1]) > 150000, (zero[0], old[0], len(zero[1]), len(old[1])))
check(f"sample preset, the skip off: and so is every f_write ({len(zfr)} fragments)", zfr == ofr, (len(zfr), len(ofr)))
check("sample preset: savexml writes the same file whatever b2_live() answers (real, forced 0, forced 1): the skip "
      "asks nothing of bank 2", forced == [new[:2]] * 2, [(f[0], len(f[1])) for f in forced])
want, cut = strip(old[1], dflt, CODE)
hold = held(r.e, dflt)
check(f"(a) sample preset, bank 2 live: savexml's file is stock's less exactly the {cut[0]} CYBERBOX attributes at their "
      f"defaults ({len(old[1]) - len(new[1]):,} B smaller), keeping the {cut[1]} off them: as many as the stores hold",
      new[0] == 1 and new[1] == want and cut == hold and cut[0] > 0, (new[0], cut, hold, where(new[1], want)))
check(f"sample preset: heap taken by the save: stock {old[2]:,} B, savexml {new[2]} B",
      new[2] == 0 and old[2] > 900_000, (new[2], old[2]))
check(f"sample preset: stack used by the write: stock {old[3]} B, savexml {new[3]} B (no deeper than stock)",
      new[3] <= old[3], (new[3], old[3]))
elements = new[1].count(b"<") - new[1].count(b"</") - 1    # opening tags, less the declaration
check(f"watchdog: stock's write never stamps the disk task's word; savexml stamps it at each of the {elements} "
      f"elements (at most {max((b - a for a, b in zip(nst, nst[1:] + [len(new[1])])), default=0):,} bytes between "
      f"stamps)",
      ost == [] and len(nst) == elements, (len(ost), len(nst), elements))
check("watchdog: the stamp savexml writes is the supervisor's counter, as FUN_080469c4 is meant to",
      wdg == (0x1234, 0), tuple(hex(w) for w in wdg))
ref_out = new[1]

# error paths, as FUN_08097148: with the skip off the writes attempted compare with stock's byte for byte; with the skip
# on (as the unit runs it), bank 2 live and erased, the result, the opens, the closes and the messages compare


def error_paths(r, how, skip):
    for label, setup in (("no FIL", lambda: r.e.w32(FILPTR, 0)),
                         ("f_open fails (FR_DISK_ERR)", lambda: setattr(r, "open_result", 1)),
                         ("f_open fails (FR_NO_PATH)", lambda: setattr(r, "open_result", 5))):
        got = []
        for fn in (STOCK_WRITER, SAVEXML):
            setup()
            res = r.save(fn, skip=skip if fn == SAVEXML else False)
            got.append((res[0], res[1], r.opens, r.closes, r.printfs))
            r.e.w32(FILPTR, FIL)
            r.open_result = 0
        check(f"error, {how}: {label}: both return 0 having written and closed nothing, with the same message "
              f"({got[1][4]})", got[0] == got[1] and got[0][0] == 0 and got[0][1] == b"" and got[0][3] == 0, got)
    for at in (0, 150):
        got = []
        for fn in (STOCK_WRITER, SAVEXML):
            r.write_fail_from = at
            res = r.save(fn, skip=skip if fn == SAVEXML else False)
            got.append((res[0], list(r.frags) if not skip else len(r.frags) > at, r.closes, r.opens, r.printfs))
            r.write_fail_from = None
        check(f"error, {how}: f_write failing from fragment {at}: both return 1, "
              + (f"attempt the same {len(got[0][1])} writes" if not skip else "go on writing past it") +
              f", open once, close once, print nothing", got[0] == got[1] and got[0][0] == 1 and got[0][2] == 1
              and len(got[0][3]) == 1 and got[0][4] == [],
              (got[0][0], got[1][0], got[0][2], got[1][2], got[0][3:], got[1][3:]))


error_paths(r, "the skip off", False)
error_paths(r, "bank 2 live", True)

# the heap beta 2 hung at (needs a real preset small enough to load under it)
if PRESET:
    r = Rig(heap=CAP_BETA2)
    check(f"heap capped at {CAP_BETA2:#x} (beta 2's hang): the sample preset still loads", r.load(xml) == 1)
    new = r.save(SAVEXML)
    old = r.save(STOCK_WRITER)
    check("heap capped at 0xFC000: savexml writes the same preset.xml, stock's writer runs into `b .` (0x0808A37C)",
          new[0] == 1 and new[1] == ref_out and old[0] == "CRASH" and old[1] == b"", (new[0], len(new[1]), old[0]))

# a heavy project, through the real loader (without SAVEXML_PRESET it was the sample preset: its runs are read again)
hx = heavy_xml()
if PRESET:
    r = Rig(heap=0x2000000)
    loaded = r.load(hx) == 1
    new = r.save(SAVEXML)
    zero = r.save(SAVEXML, skip=False)
    zfr = list(r.frags)
    old = r.save(STOCK_WRITER)
    ofr = list(r.frags)
check(f"heavy project ({len(hx):,} B of xml) loads", loaded)
c = [zero[1].count(k) for k in (b"<slice ", b"<modsource", b"<seqevent", b'type="asset"', b"&amp;", b"midicc")]
check(f"heavy project, the skip off: byte-identical ({len(zero[1]):,} B; {c[0]} slices, {c[1]} modsources, "
      f"{c[2]} events, {c[3]} assets, {c[4]} escaped &, {c[5]} CC sources)",
      zero[0] == old[0] == 1 and zero[1] == old[1] and zfr == ofr and c[0] == 20 * 128 and c[3] == 0x240
      and c[5] > 0, (len(zero[1]), len(old[1]), c))
want, cut = strip(old[1], dflt, CODE)
check(f"(a) heavy project, bank 2 live: savexml's file is stock's less exactly its {cut[0]} CYBERBOX attributes, all at "
      f"their defaults (20 pads x 16, 80 pattern layers x 5), and no lfo* on an empty pad (it has none, as in JOEBOX 2)",
      new[0] == 1 and new[1] == want and cut == held(r.e, dflt) == (20 * 16 + 80 * 5, 0)
      and not re.search(LFO1_ON_EMPTY, new[1]),
      (new[0], cut, held(r.e, dflt), where(new[1], want)))
heavy_live, heavy_all = new[1], zero[1]
check(f"heavy project: heap taken by the save: stock {old[2]:,} B, savexml {new[2]} B", new[2] == 0, new[2])
check(f"heavy project: stack used: stock {old[3]} B, savexml {new[3]} B", new[3] <= old[3], (new[3], old[3]))
for k in (b'type="note"', b'type="auto"', b'type="xyvalue"', b'type="steplen"', b'type="sceneitem"', b"cond=",
          b"velocity=", b"lencount=", b"chan=", b"mchan=", b"name="):
    check(f"heavy project carries {k.decode()}", k in new[1])

nsame, pairs = poke(r)
# savexml.c's duplicate scan compares ids: two ids share a name ONLY as its twins (feedback, quantsize), in the
# registry as this build boots it; a registration that gives a second id one of the names fails here, not in a file
check(f"registry: the only names two ids share are savexml.c's twins 0x38 / 0x39 and 0x45 / 0x47 ({nsame}: {pairs})",
      nsame == 2 and pairs == [(0x38, 0x39), (0x45, 0x47)], (nsame, pairs))
new = r.save(SAVEXML)
zero = r.save(SAVEXML, skip=False)
zfr = list(r.frags)
old = r.save(STOCK_WRITER)
check(f"poked project (repeated ids, {nsame} names two ids share e.g. {pairs}, unnamed ids, id 0 mid-store, both "
      f"string settings, every event type, CC sources, extremes, CYBERBOX settings repeated), the skip off: "
      f"byte-identical ({len(zero[1]):,} B)",
      zero[0] == old[0] == 1 and zero[1] == old[1] and zfr == list(r.frags) and nsame > 0, (len(zero[1]), len(old[1])))
want, cut = strip(old[1], dflt, CODE)
p3, p4 = params_of(new[1], b'<cell row="3" column="0" layer="0"'), params_of(new[1], b'<cell row="0" column="1" layer="0"')
lead3, lead4 = p3.strip().split(b" ")[1:5], p4.strip().split(b" ")[1:5]
check(f"(a) poked project, bank 2 live: savexml's file is stock's less exactly its {cut[0]} CYBERBOX attributes at their "
      f"defaults; a repeated setting goes by the value set last, at its first place: on an empty pad wtsweep 0 -> 1000 "
      f"left out, lforate 7 -> 100 and wtdecay 9 -> 0 written, color 5 written; on a Sample pad lforate 7 -> 100 "
      f"written (stock's), wtwave 3 -> 0 left out ({b' '.join(lead3).decode()} / {b' '.join(lead4).decode()})",
      new[0] == 1 and new[1] == want and cut == held(r.e, dflt)
      and b' wtdecay="0"' in p3 and b' color="5"' in p3 and b" wtsweep=" not in p3 and p3.count(b' lforate=') == 1
      and b' lforate="100"' in p3
      and b' lforate="100"' in p4 and b" wtwave=" not in p4,
      (new[0], cut, held(r.e, dflt), where(new[1], want), p3[:300], p4[:300]))
first = new[1].split(b"<params ", 1)[1].split(b"/>", 1)[0]
check(f"poked project: a name set three times on one <params> is ONE attribute with the last value, as tinyxml2 "
      f"keeps it (feedback=\"33\")", first.count(b" feedback=") == 1 and b' feedback="33"' in first, first[:200])
for k in (b"inputiocon=", b"outputiocon=", b"-2147483648", b"4294967295", b'step="4473924"'):
    check(f"poked project reaches {k.decode()}", k in new[1])
# Ratchets (CYBER2.6, ratchet.h): a note's +0x14 word, the hit count, is written as value2 (as an int, after cond)
# when it is non-zero, and only then; stock's writer drops it. Extremes in the poked notes' words: the file is the one
# above with exactly those attributes added, on those notes, in their order.
V2 = (0x3FFFF, 0xFFFFFFFF, 2, 8)
for k, a in enumerate(POKED_NOTES):
    r.e.w32(a + 0x14, V2[k % len(V2)])
rat = r.save(SAVEXML, skip=False)
got = []
plain = re.sub(rb'(<seqevent [^>]*type="note"[^>]*?) value2="(-?\d+)"/>', lambda m: got.append(int(m.group(2))) or m.group(1) + b"/>",
               rat[1])
want_v2 = [struct.unpack("<i", struct.pack("<I", V2[k % len(V2)]))[0] for k in range(len(POKED_NOTES))]
check(f"poked project, notes with a ratchet word ({len(POKED_NOTES)} notes: {want_v2}): savexml's file is the same file with "
      f"value2 on exactly those notes", rat[0] == 1 and plain == zero[1] and got == want_v2 and len(got) >= 2,
      (rat[0], got, want_v2, where(plain, zero[1]) if plain != zero[1] else None))
for k, a in enumerate(POKED_NOTES):
    r.e.w32(a + 0x14, 0)

# ---- a CYBERBOX project: its settings at their defaults and off them
jx = j3_project()
check(f"CYBERBOX project ({len(jx):,} B of xml) loads", r.load(jx) == 1)
s0 = snap(r.e)
seen = {(t, i): set() for t in APPLIES for i in APPLIES[t]}
for typ, cnt, raw in s0[:len(PADS) + len(LAYERS)]:
    for pid, v in entries_of(raw):
        if (typ, pid) in seen:
            seen[(typ, pid)].add(v)
thin = [(hex(t), hex(i), sorted(v)) for (t, i), v in seen.items()
        if not ({J3[i], 0, 9, 100, 1000, J3[i] + 0x10000} <= v and len(v - {J3[i]}) >= 4)]
check("CYBERBOX project: each of the 17 settings, in every cell type it applies to, is held at its default and off it, "
      "at 0, 9, 100, 1000 and its default + 0x10000 among others", not thin, thin[:6])


def lfo1_of(raw):
    d = dict(entries_of(raw))
    return {i: d[i] for i in LFO1 if i in d}


def sel_of(raw):
    d = dict(entries_of(raw))
    return d.get(0x8B) == 0 and (d.get(0x13D, 0) != 0 or d.get(0x18B, 0) > 0)   # a wtwave of 0 or below: a kept table


empty = [(k, st) for k, st in enumerate(s0[:len(PADS)]) if st[0] == 0x4C]
oscwt = [k for k, st in empty if sel_of(st[2])]
in_file = {k: {i: int(re.search(rb' %s="(-?\d+)"' % LFO1_NAMES[i].encode(),
                                params_of(jx, b'<cell row="%d" column="%d" layer="0"' % (k % 4, k // 4))).group(1))
               for i in LFO1} for k, _ in empty}
bad = [(k, lfo1_of(st[2]), in_file[k], len(entries_of(st[2]))) for k, st in empty
       if lfo1_of(st[2]) != (in_file[k] if k in oscwt else {})]
check(f"CYBERBOX project: the {len(oscwt)} empty pads the file makes Oscillator / Wavetable pads hold LFO 1 with the "
      f"file's six values (93 settings); the {len(empty) - len(oscwt)} other empty pads none (87, as stock and JOEBOX 2 "
      f"hold an empty pad's store), though the file has lfo* on them too",
      len(oscwt) >= 3 and len(empty) - len(oscwt) >= 1 and not bad, bad[:4])
new = r.save(SAVEXML)
zero = r.save(SAVEXML, skip=False)
zfr = list(r.frags)
old = r.save(STOCK_WRITER)
ncell = [old[1].count(b'type="%s"' % k) for k in (b"sample", b"samtempl", b"noteseq")]
check(f"CYBERBOX project, the skip off: byte-identical ({len(zero[1]):,} B; {ncell[0]} Sample pads, {ncell[1]} "
      f"empty pads, {ncell[2]} pattern layers written)",
      zero[0] == old[0] == 1 and zero[1] == old[1] and zfr == list(r.frags) and ncell == [10, 10, 80],
      (len(zero[1]), len(old[1]), ncell))
want, cut = strip(old[1], dflt, CODE)
check(f"(a) CYBERBOX project, bank 2 live: savexml's file is stock's less exactly its {cut[0]} CYBERBOX attributes at "
      f"their defaults, keeping the {cut[1]} off them (0, 9, 100, 1000 and default + 0x10000 included): as many as the "
      f"stores hold ({len(old[1]):,} -> {len(new[1]):,} B)",
      new[0] == 1 and new[1] == want and cut == held(r.e, dflt) and min(cut) > 0,
      (new[0], cut, held(r.e, dflt), where(new[1], want)))
loads = []
for f in (old[1], new[1]):
    scribble(r.e)
    loads.append((r.load(f), snap(r.e)))
(l1, s1), (l2, s2) = loads
diff = [hex(CELLS[k]) for k in range(len(CELLS)) if s1[k] != s2[k]]
left = [hex(CELLS[k % len(CELLS)]) for k, (_, _, raw) in enumerate(s1 + s2)
        if any(v & 0xFFFF0000 == SCRIBBLE for _, v in entries_of(raw))]
check(f"(b) CYBERBOX project: stock's file and savexml's, each loaded by FUN_08096ad8 into a block whose every store "
      f"was scribbled first, give identical stores in all {len(CELLS)} cells, no scribble left, and both are the "
      f"project as it was saved", l1 == l2 == 1 and not diff and not left and s1 == s0,
      (l1, l2, len(diff), diff[:6], left[:6], sum(a != b for a, b in zip(s1, s0))))
j3_live = new[1]

# ---- WITHOUT BANK 2: the same projects on a unit given BLACKBOX.bin alone (bank 2 erased before the registry is built)
NEW = b'<?xml version="1.0" encoding="UTF-8"?>\n<document><session version="2"></session></document>'
check("fresh project loads (bank 2 live)", r.load(NEW) == 1)
fresh_live, fresh_all = r.save(SAVEXML)[1], r.save(SAVEXML, skip=False)[1]
# what the save costs: params()'s duplicate scan compares 16-bit ids and asks the registry only for an entry that matches
# (it asked it for every earlier entry of every setting: 15.2 M instructions here, 11.4 M for the booted project on the
# auditors' rig, where JOEBOX 2's writer takes 8.25 M), counted a translated block at a time
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs  # noqa: E402
from unicorn import UC_HOOK_BLOCK  # noqa: E402
_md, _blk, n_ins = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}, [0]


def _count(uc, a, size, _):
    k = _blk.get((a, size))
    if k is None:
        k = _blk[(a, size)] = sum(1 for _ in _md.disasm_lite(bytes(uc.mem_read(a, size)), a)) or 1
    n_ins[0] += k


_h = r.e.uc.hook_add(UC_HOOK_BLOCK, _count)
r.e.uc.ctl_flush_tb()                                   # code translated before the hook would never call it
again = r.save(SAVEXML)
r.e.uc.hook_del(_h)
r.e.uc.ctl_flush_tb()
check(f"fresh project: savexml takes {n_ins[0]:,} instructions for its {len(again[1]):,} B (the scan by name: "
      f"15.2 M), the same file", again[0] == 1 and again[1] == fresh_live and 0 < n_ins[0] <= 8_500_000, n_ins[0])

fresh_cut = strip(r.save(STOCK_WRITER)[1], dflt, CODE)
rn = Rig(heap=0x2000000, nob2=True)
check("bank 2 erased in this rig: b2_present() and b2_live() answer 0", rn.call(rn.e.sym["b2_present"]) == 0
      and rn.call(rn.e.sym["b2_live"]) == 0)
J3X = [b" " + J3_NAMES[i].encode() + b"=\"" for i in J3]
# (the files bank 2 live writes are stock's less the CYBERBOX attributes at their defaults: (a) above, and here for the
# fresh project)
check(f"fresh project, bank 2 live: savexml's file is stock's less its {fresh_cut[1][0]} CYBERBOX attributes, all at "
      f"their defaults", fresh_live == fresh_cut[0] and fresh_cut[1][1] == 0 and fresh_cut[1][0] > 0, fresh_cut[1])
for label, x, live, everything in (("fresh project", NEW, fresh_live, fresh_all), ("heavy project", hx, heavy_live, heavy_all)):
    ok = rn.load(x) == 1
    got, full = rn.save(SAVEXML), rn.save(SAVEXML, skip=False)
    check(f"{label}, bank 2 erased: savexml writes it byte for byte as with bank 2 live ({len(got[1]):,} B): stock's "
          f"file less CYBERBOX's own attributes, all at their defaults; none of their names is in it, and no LFO 1 on "
          f"an empty pad. Its stores are those bank 2 live has (the skip off, the same {len(full[1]):,} B)",
          ok and got[0] == 1 and got[1] == live and not any(k in got[1] for k in J3X)
          and not re.search(LFO1_ON_EMPTY, got[1]) and full[1] == everything,
          (ok, got[0], len(got[1]), len(live), len(full[1]), len(everything), where(got[1], live)))
error_paths(rn, "bank 2 erased", True)
ok = rn.load(jx) == 1
sn = snap(rn.e)
diff = [hex(CELLS[k]) for k in range(len(CELLS)) if sn[k] != s0[k]]
check("CYBERBOX project loaded with bank 2 erased: the same stores as with bank 2 live, in all 715 cells (every "
      "Wavetable, Oscillator, colour and name value, LFO 1 on the empty Oscillator / Wavetable pads)",
      ok and not diff, (ok, diff[:6]))
got = rn.save(SAVEXML)
check(f"... saved there: the file bank 2 live writes, byte for byte ({len(got[1]):,} B)", got[1] == j3_live,
      where(got[1], j3_live))
scribble(r.e)
ok = r.load(got[1]) == 1
diff = [hex(CELLS[k]) for k in range(len(CELLS)) if snap(r.e)[k] != s0[k]]
check("... and that file loaded with bank 2 live again (every store scribbled first): the project, every value intact",
      ok and not diff, (ok, diff[:6]))

print(f"{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
