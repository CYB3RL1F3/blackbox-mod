"""The needles of Main+'s eight knobs, and of TIME in SYNC's place (ccvis.c ccv_pf, padfx.c pdfx_heard), as Main's: whole firmware, the pixels of the LCD, on a
pad of each of the nine kinds.
- a knob with a source: the grey needle on the number the sound reads, frame after frame, the white one on the setting; the setting
  itself never moves; an LFO takes a list's through all its names;
- the grey needle is there on the screen for the knobs whose number is not the setting, and for no other;
- Mod Wheel, alone on a knob: the number and the white needle go with it, the number in cyan, the setting's dot at its place, no grey
  needle, as on Main; with ENV on the same knob: white the setting + the wheel, grey all of it; back at 0: the setting again;
- no source: no grey needle."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from page2rig import *

GREY, CYAN, DOT = 22, 5, 57
u = Unit(mods=[("pfcutoff", "lfo2", 0, 1000), ("pfmode", "lfo2", 0, 1000), ("pfilter", "lfo2", 0, 1000), ("pddiv", "lfo2", 0, 1000), ("pdtime", "lfo2", 0, 1000),
               ("pfres", "velocity", 0, -900), ("pdsend", "modwheel", 0, 500), ("pdfeedback", "env1", 0, 400),
               ("pdfeedback", "modwheel", 1, 300)])
s, e = u.s, u.e
u.load(re.sub(r'(lfo2rate|lfo2wave)="[^"]*"', "", re.sub(r'(<params (?=[^>]*cellmode))', r'\1midimode="1" lfo2rate="13" lfo2wave="0" ', re.sub(r'midimode="[^"]*"', "", u.xml))))
PF = cvalue("J3_PF", "padfx.h")
PADS_AT, PAD_N = cvalue("offsetof(struct pf, p)", "padfx.h"), cvalue("sizeof(struct pf_pad)", "padfx.h")
CACHE = s.call(e.sym["master_block_b2"] | 1)[1] + cvalue("LFO_GREY_OFFSET", "lfo.h") + 4
ORDER = [0x0EB, 0x0EC, 0x0ED, 0x0EE, 0x182, 0x183, 0x194, 0x17D, 0x184]  # struct pf's order
rf = lambda a: struct.unpack("<f", u.uc.mem_read(a, 4))[0]


def heard(kind, i, pid=0):
    """what the sound reads of Main+'s knob i (or of the setting pid), in the setting's units"""
    r, c = KINDS[kind][:2]
    v = rf((u.r32(u.j3 + PF) & ~1) + PADS_AT + PAD_N * (4 * r + c) + 4 * ORDER.index(pid or IDS2[i]))
    return int(v * TIME_TOP + 0.5) if pid == TIME_ID else int(v + 0.5) if i in LISTS else int(v * 1000 + 0.5)


def gk(i):
    """knob i's place in the cache: (grey, white, the grey needle's ends, its setting, drawn)"""
    b = u.uc.mem_read(CACHE + 28 * i, 28)
    g, w, *p = struct.unpack_from("<ii4h", b)
    return g, w, p, *struct.unpack_from("<HB", b, 20)


def count(p, i, colour):
    """the pixels of a colour in knob i's square"""
    x, y, w, h = u.rect(u.knob(i))
    return sum(p[(H - 1 - b) * W + a] == colour for a in range(max(x, 0), min(x + w, W)) for b in range(max(y, 0), min(y + h, H)))


NAMES = list(KINDS)[:-1]
MUTE = "multi"                                  # (its folder is empty: no note sounds, so VEL and ENV are 0 there)
HOW, SEND = 7, 5
SRC = [i for i in range(8) if i not in (HOW, SEND)]
went, times = [set() for _ in range(8)], set()
for kind in NAMES:
    r, c = KINDS[kind][:2]
    u.show(kind, 0, 1)
    held = u.vals()
    s.pad_msg(0x42, r, c, 60, 60)
    u.steps(3)
    bad, seen, drawn = [], {i: set() for i in range(8)}, 0
    for n in range(50):
        for _ in range(4):
            assert s.audio_block(), s.b.crashes
        u.steps(1)
        for i in SRC:
            g, w, p, pid, show = gk(i)
            seen[i].add(g)
            drawn += show
            if pid != IDS2[i] or g != heard(kind, i) or w != held[i]:
                bad.append((n, MAIN2[i], hex(pid), g, heard(kind, i), w, held[i]))
    check(f"{kind}: 50 frames with a note held: every grey needle on the number the sound reads, the white one on the setting", not bad and u.vals() == held and
          drawn > 80, (len(bad), bad[:3], drawn))
    for i in range(8):
        went[i] |= seen[i]
    s.pad_msg(0x43, r, c, 60, 0)
    u.steps(4)
    p = u.pic()
    some = [count(p, i, GREY) for i in range(8)]
    check(f"{kind}: ...drawn in grey on the knobs that have a source, none on the delay's Mode", (some[2] > 4 or kind == MUTE) and not some[HOW] and
          all((some[i] > 0) == bool(gk(i)[4]) for i in SRC if i not in (0, 1, 3, 4)), (some, [gk(i)[4] for i in range(8)]))
    # ---- Mod Wheel on Send and, with ENV, on Feedback
    base = [count(p, 5, c) for c in (GREY, CYAN, DOT)]
    u.midi(0xB0, 1, 127, n=3)
    p = u.pic()
    now = [count(p, 5, c) for c in (GREY, CYAN, DOT)]
    check(f"{kind}: Mod Wheel at its top: on Send the number in cyan, the setting's dot, no grey; the settings stay", base == [0, 0, 0] and now[0] == 0 and now[1] > 20 and
          now[2] == 4 and u.vals() == held and heard(kind, 5) == 496, (base, now, u.vals(), heard(kind, 5)))
    s.pad_msg(0x42, r, c, 60, 60)
    u.steps(6)
    g, w, _, _, show = gk(6)
    check(f"{kind}: ...on Feedback the white needle on the setting + the wheel, the grey one on that + ENV", (w, g) == (698, heard(kind, 6)) and (g > w and show or kind == MUTE), (g, w, heard(kind, 6), show))
    s.pad_msg(0x43, r, c, 60, 0)
    u.midi(0xB0, 1, 0, n=6)
    p = u.pic()
    check(f"{kind}: ...back at 0: the setting again", [count(p, 5, c) for c in (GREY, CYAN, DOT)] == base and gk(6)[1] == held[6] and heard(kind, 5) == held[5], (gk(6), heard(kind, 5)))
    # ---- the delay's Mode Off, Normal or PingPong: TIME's own, where SYNC's was
    u.on(u.knob(HOW))
    for _ in range(9):
        if is_free(u.vals()[HOW]):
            break
        u.enc(3, -100)
    held, bad, grey = u.vals(), [], 0
    for n in range(24):
        for _ in range(4):
            assert s.audio_block(), s.b.crashes
        u.steps(1)
        g, w, p, pid, show = gk(AT_TIME)
        times.add(g)
        if pid != TIME_ID or g != heard(kind, AT_TIME, TIME_ID) or w != held[AT_TIME]:
            bad.append((n, hex(pid), g, heard(kind, AT_TIME, TIME_ID), w, held[AT_TIME]))
        if n % 8 == 7:
            grey += (count(u.pic(), AT_TIME, GREY) > 0) == bool(show)
    check(f"{kind}: TIME: 24 frames, the grey needle on the number the sound reads, the white one on the setting", u.names() == MAIN3 and not bad and grey == 3 and
          u.vals() == held and held[AT_TIME] == TIME_DEF, (u.names(), bad[:3], grey))
check("TIME's grey needle went through many places, from the bottom of its list to its top", len(times) > 40 and min(times) == 0 and max(times) == TIME_TOP, (len(times), min(times), max(times)))
check("over all of them the LFO took the grey needles of Mode, Filter and Sync through every name, Cutoff's through many places",
      went[1] == set(range(4)) and went[3] == set(range(3)) and went[4] == set(range(17)) and len(went[0]) > 100, [sorted(went[i])[:18] for i in (0, 1, 3, 4)])
check("no crash, no wild read", not s.b.crashes and not s.b.wild, (s.b.crashes, s.b.wild[:3]))
done()
