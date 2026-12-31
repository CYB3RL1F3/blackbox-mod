"""CYBER2.8, what a .clip / .seq request costs and leaves (saveload.c, fragxml.c), on test_saveload.py's rig
(slrig.py): the whole firmware, an exFAT card behind the firmware's own FatFs, stand-ins for the contents.

  leak     100 saves and 100 loads: the heap, permanent memory and the card's clusters as before them; 2.11: UNDO's file one and
           the same while nothing is begun, two in turn once loads are
  cost     each pass of the disk task (instructions, transfers, sectors; its stack) for 3 KB saved and loaded, beside a
           project's save, its load and a sample's stream on the same card; 2.11: the pass that writes the old pad for UNDO keeps
           to the same limits; a page's, 16 pads, to a project's save
  writer   a pad and a sequence written by fragxml.c = the project's own text, and the settings a project leaves out
           because they are at their default
  take     a LIVE REC take too long for the encode buffer, in a .clip and in a project: whole, every transfer aligned
  nob2     without bank 2 the command kind does nothing
Arguments: the sections to run (all).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import base64
import random
import re
import struct
import time

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC

import fwrig
from slrig import *  # noqa: F403

ONLY = sys.argv[1:]
want = lambda n: not ONLY or n in ONLY  # noqa: E731
PRESET = "\\Presets\\Boot\\preset.xml"
PADS = APP + 0x1840


def project_there(xml, files=None, passes=3):
    """a card with this project on it, loaded as the Projects screen does"""
    c = new_card({PRESET: xml, **(files or {})})
    request_project()
    for _ in range(passes):
        disk()
        frame()
        s.audio_block()
    return c


def saved_project(c):
    """the project saved by savexml on this card, as the disk task does it -> its bytes"""
    a = [w32(DISK + o) for o in (0x2B0, 0x2B4, 0x2BC)]
    path = text(fwrig.SCRATCH + 0x100, "\\Presets\\Boot\\out.xml")
    ok, r = s.call(S["savexml"], path, *a, on="disk", count=2_000_000_000)
    assert ok and r == 1, (r, s.b.crashes)
    return c.tree()["\\Presets\\Boot\\out.xml"]


card = new_card({PRESET: BOOTED})
fresh()
PUT = e.stubs[S["cf_write"]]
HEAD = b'\xef\xbb\xbf<?xml version="1.0" encoding="UTF-8"?>\n<document>\n    <session version="2">\n        <cell'
TAIL = b"</cell>\n    </session>\n</document>\n"


def writes_pad(cell, layer=0):
    """the next saves write this pad's <cell> (and this pattern layer's) with fragxml.c, as clipfile.c and seqfile.c do"""
    e.w32(0x72008FF0, cell)
    e.w32(0x72008FF4, layer)
    e.stubs[S["cf_write"]] = lambda: uc.reg_write(UC_ARM_REG_PC, X["x_pad"] | 1)


BEGIN = snapshot()


# ------------------------------------------------------------------------------------------------ leak
if want("leak"):
    card = new_card(None, 1024)
    setc(cells=6, longval=900)
    was = free = None
    ends = set()
    for i in range(100):
        name = f"Take {i}"
        assert save(stem=name) == WAIT
        ends.add(finish(frames=False)["status"])
        assert load(path=f"\\Clips\\{name}.clip") == WAIT
        disk()
        gui("sl_frame", state())
        assert result() is None and getc("begins", 0) == i
        disk()                                        # UNDO's file
        gui("sl_frame", state())
        ends.add(result()["status"])
        if i == 15:                                   # (the queue's 16 slots have their strings, permanent, from then on)
            was, free = heap(), card.img.free()
    tree = card.tree()
    old = undo_files()
    check("100 saves and 100 loads: the heap and permanent memory as after the 16th", ends == {OK} and heap() == was and
          blocks() == [], (ends, was, heap(), blocks()))
    check("... 100 files, all alike, each its own cluster (the folder grew by 1 to 3); one more, UNDO's, the same all along", len(tree) == 102
          and card.check() and len({v for k, v in tree.items() if v and k not in old}) == 1 and list(old) == [UNDO1] and holds(old[UNDO1], 1 << 6)
          and 0 < free - 84 - card.img.free() < 4, (len(tree), free, card.img.free(), list(old)))
    n = len(card.ops)
    for i in range(100):
        gui("sl_frame", state())
        disk()
    check("... nothing done on the card once they have ended", len(card.ops) == n, len(card.ops) - n)
    setc(begin_ret=[WAIT] * 2, frame_ret=[OK] * 2)
    ends, bad, was, free = set(), [], heap(), card.img.free()
    gain = next(i for i in range(0x1F4) if bytes(uc.mem_read(s.call(0x0808E33C, i, on="disk")[1] or SCR + 0x3F0, 7)) == b"gaindb\0")
    for i in range(20):
        s.setting(PADS + 0xF0 + 2 * 0x30, gain, -100 - i)          # (the pad's own, another one each time)
        assert load(path="\\Clips\\Take 7.clip") == WAIT
        ends.add(finish()["status"])
        now = undo_files()
        got = [(re.search(rb' gaindb="(-?\d+)"', t).group(1), holds(t, 1 << 6)) for t in (now.get(UNDO1), now.get(UNDO2)) if t]
        if gui("sl_undo_is") != 1 or got != [(b"%d" % (-100 - k), True) for k in ((i, i - 1) if i % 2 == 0 else (i - 1, i)) if k >= 0]:
            bad.append((i, got))
    check("... 20 loads that are begun: the pad before each is there to go back to, in two files in turn; a cluster each, nothing else taken",
          ends == {OK} and not bad and heap() == was and blocks() == [] and free - card.img.free() == 1 and card.check()
          and len(card.tree()) == 103, (ends, bad[:3], was, heap(), free, card.img.free(), len(card.tree())))
    restore(BEGIN)

# ------------------------------------------------------------------------------------------------ cost
if want("cost"):
    WAV = {f"\\Presets\\Boot\\s{i}.wav": fwrig.wav16(96000, seed=i) for i in range(2)}

    class Meter:
        """what the disk task does in a pass: (instructions, transfers, sectors, bytes of its stack)"""

        def __enter__(self):
            self.n, self.low, self.c = 0, s.disk_sp, ON_IT[0]
            self.ops = len(self.c.ops)
            self.h = [uc.hook_add(UC_HOOK_CODE, self.one), uc.hook_add(UC_HOOK_MEM_WRITE, self.put, begin=s.disk_sp - 8184,
                                                                        end=s.disk_sp)]
            return self

        def one(self, *_):
            self.n += 1

        def put(self, _u, _a, addr, *_):
            self.low = min(self.low, addr)

        def __exit__(self, *_):
            for h in self.h:
                uc.hook_del(h)

        def got(self):
            o = self.c.ops[self.ops:]
            return self.n, len(o), sum(x[2] for x in o), s.disk_sp - self.low

    def passes(limit=40):
        """disk passes until the request has ended -> each one's cost"""
        out = []
        while len(out) < limit:
            with Meter() as m:
                disk()
            out.append(m.got())
            gui("sl_frame", state())
            if result():
                return out
        raise AssertionError("it did not end")

    def show(what, l):
        l = l if isinstance(l, list) else [l]
        print(f"     {what:44s}" + "; ".join(f"{a:,} instr, {b} transfers, {c} sectors, stack {d:,}" for a, b, c, d in l))
        return l

    x = BOOTED.decode()
    x = x.replace('filename="" type="samtempl"', 'filename=".\\s0.wav" type="sample"', 1)
    card = project_there(BOOTED, WAV, 2)
    fresh()
    setc(cells=12)
    assert save() == WAIT
    a = show("3 KB saved, the folder made", passes())
    size = len(card.tree()["\\Clips\\Bass.clip"])
    assert save() == WAIT
    b = show("... again: Bass 2", passes())
    assert load() == WAIT
    c = passes()
    show(f"{size:,} bytes loaded", c[0])
    show("... UNDO's file, the pad it replaces", c[1:])
    setc(cells=12)
    assert save(CLIPS, 0, stem="Page") == WAIT and finish()["status"] == OK and load(CLIPS, 0, "\\Clips\\Page.clipgrp") == WAIT
    g = passes()
    show("a page's UNDO file, its 16 pads", g[-1])
    old = undo_files()
    with Meter() as m:
        saved_project(card)
    p = show(f"a project saved ({len(card.tree()[chr(92) + 'Presets' + chr(92) + 'Boot' + chr(92) + 'out.xml']):,} bytes)", m.got())
    card = new_card({PRESET: x.encode(), **WAV})
    request_project()
    with Meter() as m:
        disk()
    q = show("a project loaded", m.got())
    smp, nothing = [], []
    for _ in range(12):
        with Meter() as m:
            disk()
        frame()
        s.audio_block()
        (smp if m.got()[1] else nothing).append(m.got())
    smp = show("its sample then, the busiest pass", max(smp, key=lambda v: v[2]))
    print(f"     (a pass that finds nothing to do: {min(v[0] for v in nothing):,} instr)")
    ours = a + b + c
    top = [max(v[i] for v in ours) for i in range(4)]
    check(f"3,000 bytes: {size:,}", 2800 < size < 3300)
    check("a load's passes: its read, then UNDO's file (a page's: the 16 pads), neither read nor written by the other", len(c) == 2 and len(g) == 3
          and holds(old[UNDO1], 0xFFFF) and list(old) == [UNDO1], (len(c), len(g), list(old)))
    check("a page's UNDO file: under a project's save, in instructions, transfers, sectors, stack", all(g[-1][i] < p[0][i] for i in range(4)), (g, p))
    check("the longest pass is under a project's save and its load, in instructions, transfers and sectors",
          all(top[i] < min(p[0][i], q[0][i]) for i in range(2)) and top[2] < p[0][2], (top, p, q))
    check("... and reads or writes fewer sectors than one pass of a sample's stream", top[2] <= smp[0][2], (top, smp))
    check("... instructions, transfers, stack at most 400,000, 40, 2,600", top[0] <= 400_000 and top[1] <= 40 and top[3] <= 2600, top)
    restore(BEGIN)

# ------------------------------------------------------------------------------------------------ writer
if want("writer"):
    DEFAULTS = [(int(a, 16), int(b)) for a, b in re.findall(r"^    \{0x([0-9a-f]+), (-?\d+)\}", open("src/xml/j3_xml.c").read(), re.M)]
    assert len(DEFAULTS) == 17
    ATTR = re.compile(rb' ([a-z0-9_]+)="([^"]*)"')
    NAME = {}
    for i, _ in DEFAULTS:
        ok, a = s.call(0x0808E33C, i, on="disk")
        NAME[i] = bytes(uc.mem_read(a, 32)).split(b"\0")[0]
    x = BOOTED.decode()
    m = re.search(r'<cell row="0" column="0" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
    x = x.replace(m.group(0), m.group(0) + "".join(f'<modsource dest="{d}" src="{q}" slot="{n}" amount="{v}"/>\n' for d, q, n, v in (
        ("res", "lfo1", 0, 500), ("pitch", "midicc", 0, -300), ("gaindb", "velocity", 1, 1000)))
        .replace('src="midicc"', 'src="midicc" mchan="3" ccnum="74"'))
    seq = re.search(r'<cell row="0" column="0" layer="1" seqsublayer="0"[^>]*>.*?</cell>', x, re.S)
    ev = "".join(f'<seqevent step="{k}" chan="{256 + k % 4}" type="note" strtks="{960 * k + 7}" pitch="{36 + k}" lencount="1" '
                 f'lentks="{900 + k}" velocity="{100 - k}"{f' value2="{k}"' if k % 3 == 1 else ""}/>\n' for k in range(16))
    sq = seq.group(0)
    sq = re.sub(r"<sequence\s*/>|<sequence>\s*</sequence>", lambda _: f"<sequence>\n{ev}</sequence>", sq)
    assert ev in sq, sq[-300:]
    card = project_there(x.replace(seq.group(0), sq).encode())
    card.bad.clear()
    pad0 = w32(DISK + 0x2BC)                              # the block saved_project writes (savexml.inc PAD, SEQ)
    layer = pad0 + 0x3C0
    for what, off in (("every CYBERBOX setting at its default", 0), ("... at another value", 1)):
        for n, (i, v) in enumerate(DEFAULTS):
            s.setting(pad0, i, v + off)
            if n < 5:
                s.setting(layer, i, v + off)
        project = saved_project(card)
        writes_pad(pad0, layer)
        assert save() == WAIT
        r = finish(frames=False)
        clip = card.tree()["\\Clips\\" + r["name"]]
        pad = re.search(rb'<cell row="0" column="0" layer="0" filename=""[^>]*>.*?</cell>', project, re.S).group(0)
        sq = re.search(rb'<cell row="0" column="0" layer="1" seqsublayer="0".*?</cell>', project, re.S).group(0)
        ours = re.findall(rb"<cell.*?</cell>", clip, re.S)
        bad, left_out = [], set()
        for name, a, b in (("pad", pad, ours[0]), ("sequence", sq, ours[1])):
            pa, pb = (re.search(rb"<params([^>]*)/>", z).group(1) for z in (a, b))
            pa, pb = ATTR.findall(pa), ATTR.findall(pb)
            extra = [z for z in pb if z not in pa]
            if [z for z in pb if z not in extra] != pa:                    # the same ones, in the same order
                bad.append((name, "settings"))
            if [z for z in extra if z not in [(NAME[i], str(v).encode()) for i, v in DEFAULTS]]:
                bad.append((name, "more", extra))
            left_out |= {(name, k) for k, _ in extra}
            rest = [re.sub(rb"<params[^>]*/>", b"", z) for z in (a, b)]     # modulation and events, byte for byte
            if name == "pad":
                rest = [rest[0].replace(b' row="0" column="0" layer="0" filename=""', b"").replace(b"<slices/>", b""), rest[1]]
                rest = [re.sub(rb"\s*\n\s*", b"\n", z) for z in rest]
            if rest[0] != rest[1] or (name == "pad" and rest[0].count(b"<modsource") < 3) or (
                    name == "sequence" and rest[0].count(b"<seqevent") != 16):
                bad.append((name, rest))
        check(f"a pad and a sequence, {what}: a project's own text" + (f", and the {len(left_out)} it leaves out" if not off else
              ", nothing more"), r["status"] == OK and not bad and (len(left_out) == 0 if off else len(left_out) > 15), (bad, left_out))
    check("... every transfer from a word's address in uncached memory (the text goes on after each modulation source, at any "
          "byte of the file)", not card.bad and any(o[2] > 1 for o in card.ops), card.bad[:3])
    e.stubs[S["cf_write"]] = PUT
    restore(BEGIN)

# ------------------------------------------------------------------------------------------------ take
if want("take"):
    def varint(v):
        out = b""
        while v >= 0x80:
            out += bytes([v & 0x7F | 0x80])
            v >>= 7
        return out + bytes([v])
    rng, evs, pos = random.Random(28), [], 0
    for i in range(5000):
        evs.append((pos, struct.unpack("<I", struct.pack("<f", rng.uniform(-1, 1)))[0]))
        pos += rng.randrange(1, 300)
    raw = bytes([0x20, 0xFF]) + varint(0) + varint(pos + 10) + varint(len(evs))
    pp = pb = 0
    for p, b in evs:
        d = (b - pb + 0x80000000) % 0x100000000 - 0x80000000
        raw += varint(p - pp) + varint(((d << 1) ^ (d >> 31)) & 0xFFFFFFFF)
        pp, pb = p, b
    raw += struct.pack("<H", sum(raw) & 0xFFFF)
    b64 = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    src = "lv" + "'".join(b64[k:k + 448] for k in range(0, len(b64), 448))
    x = BOOTED.decode()
    m = re.search(r'<cell row="0" column="0" layer="0" filename="" type="samtempl">\n *<params [^\n]*/>\n', x)
    x = x.replace(m.group(0), m.group(0) + f'<modsource dest="res" src="{src}" slot="0" amount="500"/>\n')
    c = project_there(x.encode(), passes=6)
    c.bad.clear()
    n = len(c.ops)
    out = saved_project(c)
    took = [o for o in c.ops[n:] if o[0] == "w"]
    line = f' src="{src}"'.replace("'", "").encode()
    check(f"a take of {len(evs):,} events, {len(src):,} characters, in a project: whole", out.count(line) == 1 and c.check(),
          len(out))
    check("... every transfer from a word's address in uncached memory (or FatFs's own window)", not c.bad, c.bad[:3])
    big = [o[2] for o in took if o[2] > 1]
    check(f"... the take's sectors a cluster at a time (4 KB here): {sum(big)} in {len(big)} transfers",
          len(big) <= len(src) // 4096 + 2 and sum(big) >= len(src) // 512 - 4, big)
    writes_pad(PADS)
    assert save() == WAIT
    r = finish(frames=False)
    d = c.tree()["\\Clips\\Bass.clip"]
    check("... in a .clip: whole, the text around it in its place", r["status"] == OK and d.count(line) == 1 and
          re.sub(rb' src="lv[^"]*"', b"", d).startswith(HEAD) and d.endswith(TAIL) and
          re.search(rb'<modsource dest="res" src="lv[^"]*" slot="0" amount="500"/>', d), (r, len(d)))
    check("... every transfer as well", not c.bad, c.bad[:3])
    parts = [len(d) - n for n in (1, 5000, 30000)]
    bad = []
    for left in (0, 1, 3, 7, 9):                       # clusters of 4 KB left: it does not fit
        k = new_card(None, 32 + left)
        while k.img.free() > left:
            k.img.alloc(k.img.free() - left)
        save(folder="")
        r = finish(frames=False)
        if r["status"] != FULL or any(p.endswith(".clip") for p in k.tree()):
            bad.append((left, r))
    check("... a card with too little left for it: said, no cut file", not bad, bad)
    e.stubs[S["cf_write"]] = PUT

# ------------------------------------------------------------------------------------------------ without bank 2
if want("nob2"):
    u = fwrig.Sim(fwrig.IMAGE, b2live=False)
    assert u.ok, u.b.crashes
    u.settle(5)
    r32 = lambda a: u.e.r32(a) & 0xFFFFFFFF  # noqa: E731
    seen = lambda: (r32(fwrig.TOP), r32(fwrig.LOW), r32(0x24002E7C), r32(DISK + 0x2A8), r32(DISK + 0x2AC),  # noqa: E731
                    bytes(u.uc.mem_read(APP + 0x1840, 0x3000)))
    b2 = bytes(u.uc.mem_read(0x08100000, 0x40))
    before, w = seen(), r32(DISK + 0x124)
    opened = []
    u.uc.hook_add(UC_HOOK_CODE, lambda *_: opened.append(1), None, 0x08086534, 0x08086534)
    u.uc.mem_write(DISK + 0x20 + (w & 15) * 16, struct.pack("<IBB", 0, CMD, 0))
    u.e.w32(DISK + 0x124, w + 1)
    assert u.disk_step(), u.b.crashes
    check("bank 2 erased: the command kind is taken out of the queue and does nothing (no file, no memory, no answer)",
          set(b2) == {0xFF} and r32(DISK + 0x120) == w + 1 and seen() == before and not opened, (b2[:4], opened))
    ok, r, x = u.save_project()
    check("... a project's save as with it", ok and r and x == BOOTED, len(x))

print(f"-- {time.time() - T0:.0f} s\n" + (f"{len(FAILS)} FAIL" if FAILS else "all pass"))
sys.exit(1 if FAILS else 0)
