"""The pad filter's and the pad delay's nine settings (padfx.c), stored: whole firmware, noise at power-on, the app's own
messages, real files.
- registered under nine names of their own, eight letters at most on a knob; three older names (2.9's two, a 2.10 test build's
  Mode) lead to the settings that took their place (test_paddelay7.py: their files); without bank 2 their numbers are nobody's;
- not used: nothing in a pad's store, nothing in the file (their defaults written in one change nothing), no memory taken;
- turned: in the store and heard in the same frame, the delay's Mode there with any of the delay's others (the file says it, Off too); saved, loaded, copied, pasted, cut, in a .clip and out of it;
- a Slicer pad with its slices' eight Directions and these nine: 127 settings, all there (its store has 144 places since 2.12) and no add is ever dropped;
- a file with numbers no knob can give: held to the range;
- the state: its memory taken once, cleared, inside a critical section, never when it would leave less than 24 KB, always when 64 KB are free
  (what every other take of ours leaves).
test_padfx_drop.py: what stops the old repeats. test_padfx_mod.py, test_padfx_cc.py, test_padfx_rec.py: what moves the settings."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from padfxrig import *
from page2rig import cvalue
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0

LABEL = ["Cutoff", "Res", "Mode", "Filter", "Sync", "Feedback", "Send", "Mode", "Time"]
NAMES = {MODE: ["Low", "Band", "High", "Notch"], FILT: ["Off", "On", "Delay"], HOW: HOWS,
         SYNC: ["1/64", "1/32", "1/16", "1/8T", "1/16D", "1/8", "1/4T", "1/8D", "1/4", "1/2T", "1/4D", "1/2", "1/2D", "1 bar", "2 bar", "4 bar", "8 bar"],
         TIME: [f"{n} ms" for n in (*range(5, 100), *range(100, 300, 2), *range(300, 1000, 5), *range(1000, 2000, 10), *range(2000, 4001, 20))]}
OLD = {"pdsync": 0x182, "pdpingpong": 0x17D, "pdmode": 0x17D}               # the older names, and what they are now
DIRS = {f"slicedir{k}": 0x5555 + k for k in range(8)}
DIR_IDS = [0x114, 0x160, 0x115, 0x16F, 0x17B, 0x111, 0x112, 0x113]
SET16 = [250, 750, 2, 2, 9, 610, 330, 3, 107]                                 # no default among them
AT = dict(zip(XML, SET16))
HEAP_TOP, PERM_LOW = 0x24000088, 0x2400008C


def registry(u):
    """{id: (kind, label, names or (lowest, highest), xml name)}"""
    r = u.r32(u.r32(0x0808E248))
    text = lambda a: bytes(u.uc.mem_read(a, 24)).split(b"\0")[0].decode("latin1") if a >> 24 == 8 else ""
    out, u.number = {}, {}
    for i in range(500):
        w = struct.unpack("<IIIIiiI", u.uc.mem_read(r + i * 0x1C, 0x1C))
        if w[0] & 0xFFFF:
            u.number[i] = w[0] & 0xFFFF
            out[i] = (w[0] >> 16 & 0xFF, text(w[1]), [text(u.r32(w[2] + 4 * k)) for k in range(w[3])] if w[2] else (w[4], w[5]), text(w[6]))
    return out


# ---- without bank 2
v = Unit(b2live=False)
r0 = registry(v)
check("without bank 2 none of the nine numbers is registered (stock's nor bank 1's), nor the older names",
      not [hex(i) for i in IDS if i in r0] and not [e for e in r0.values() if e[3] in OLD], [hex(i) for i in IDS if i in r0])
v.load(v.project({0: (0, AT, [("pfcutoff", "lfo2", 0, 500)], 0)}))
v.s.pad_msg(0x42, 0, 0, 60, 100)
v.steps(20)
x = v.save()
check("...a project that has them loads and plays; they are not kept, as any setting it does not know",
      not v.s.b.crashes and not v.ours(0) and not [n for n in XML if n + "=" in x], (v.s.b.crashes, v.ours(0)))
del v

# ---- registered
u = Unit()
lost = []                                       # stock's add (FUN_08093ef6) to a store that is full: dropped without a word


def add(uc, a, sz, _):
    st = uc.reg_read(UC_ARM_REG_R0)
    if u.r16(st + 10) >= u.r16(st + 12):
        lost.append(hex(st))


u.uc.hook_add(UC_HOOK_CODE, add, begin=0x08093EF6, end=0x08093EF6)
u.uc.ctl_flush_tb()
r = registry(u)
bad = [(LABEL[k], r.get(i)) for k, i in enumerate(IDS) if r.get(i) != (5 if k in NAMES else 8, LABEL[k] + ":", NAMES.get(k, (0, 1000)), XML[k])]
check("the nine are registered: four in percent, five lists, Time's of 536 from 5 ms to 4000", not bad, bad)
xml = [e[3] for e in r.values()]
check("...under names no other setting has in the file", all(xml.count(n) == 1 for n in XML), [n for n in XML if xml.count(n) != 1])
old = {e[3]: (i, u.number[i]) for i, e in r.items() if i != u.number[i] or e[3] in OLD}
check("the three older names lead to the settings that took their place, from places no setting has; no other place says another's number",
      {n: b for n, (a, b) in old.items()} == OLD and not [a for a, b in old.values() if a in IDS or a in r0], old)

# ---- not used
plain = {0: (0, {}, [("panpos", "lfo2", 0, 300)], 0), 1: (2, {}, [], 1), 2: (0, {"oscshape": 1}, [], None)}
low = u.r32(PERM_LOW)
u.load(u.project(plain))
ref = u.save()
n = [u.count(p) for p in range(16)]
check("a project without them: 110 settings in a Sample or Slicer pad's store, as ever, no state, no memory",
      n[:2] == [110, 110] and u.pf() == 0 and u.r32(PERM_LOW) == low, (n, hex(u.pf()), hex(low), hex(u.r32(PERM_LOW))))
check("...its file has none of the names", not [n for n in XML if n + "=" in ref])
u.load(u.project({p: (m, {**dict(zip(XML, DEF)), **at}, sl, w) for p, (m, at, sl, w) in plain.items()}))
check("...with all nine at their defaults in the file: the same stores, saved again byte for byte the same, no state",
      [u.count(p) for p in range(16)] == n and u.save() == ref and u.pf() == 0, ([u.count(p) for p in range(3)], hex(u.pf())))

# ---- the state
top, need = u.r32(HEAP_TOP), HEAD + 16 * PAD_N
order, sizes = [], []
for a, name in ((0x08087FD8, "in"), (0x0804436C, "take"), (0x08088024, "out")):
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a_, sz, w: watch and order.append(w) or w == "take" and sizes.append(uc.reg_read(UC_ARM_REG_R0)), name, begin=a, end=a)
u.uc.ctl_flush_tb()
watch = False
sizes.clear()
whole = cvalue("(sizeof(struct pf) + 15u) & ~15u", "padfx.h")
u.w32(HEAP_TOP, u.r32(PERM_LOW) + 0x6000 + whole - 16)         # room for it, but 16 bytes short of the 24 KB
u.turn(0, CUT, 400)
u.steps(3)
check("first use with too little memory: nothing taken, asked for again", u.pf() == 1 and not sizes, (hex(u.pf()), sizes))
u.w32(HEAP_TOP, u.r32(PERM_LOW) + 0x10000)                     # the 64 KB the others leave
watch = True
u.steps(1)
watch = False
u.w32(HEAP_TOP, top)
i = order.index("take") if "take" in order else 0
check("...room again: taken at the next frame, once, inside a critical section",
      u.pf() > 2 and len(sizes) == 1 and order[i - 1:i + 2] == ["in", "take", "out"], (hex(u.pf()), sizes, order))
u.steps(20)
f = u.pf()
held = u.r16(f + cvalue("offsetof(struct pf, held)", "padfx.h"))        # (2.10: the first word is the pads in use, and Cutoff alone is no use)
check("...cleared (it was noise): every other pad at its defaults, that one held, none in use, no source, nothing to drop",
      all(u.vals(p) == heard(DEF) for p in range(1, 16)) and u.vals(0) == heard([400] + DEF[1:]) and [u.r16(f + 2 * i) for i in range(5)] == [0, 0, 0, 0, 0] and held == 1,
      ([u.vals(p) for p in range(3)], [hex(u.r16(f + 2 * i)) for i in range(5)], hex(held)))

# ---- turned by hand, on the pad's page
bad = []
u.show(0)
for k in range(N_SET):
    before = u.count(0)
    u.turn(0, k, SET16[k])
    if u.ours(0).get(k) != SET16[k] or u.val(0, k) != heard(SET16)[k] or u.count(0) != before + {CUT: 0, SYNC: 2, HOW: 0}.get(k, 1):    # (Cutoff was there; the Mode comes with the first of the delay's)
        bad.append((LABEL[k], u.ours(0), u.vals(0), u.count(0)))
check("each turned: in the store from then on, heard in the same frame", not bad, bad[:3])
x = u.save()
row = re.search(r'<cell row="0" column="0" layer="0" filename="[^"]+" type="sample">\n *<params ([^\n]*)/>', x).group(1)
check("...the file says them on that pad only", all(f' {n}="{s}"' in " " + row for n, s in AT.items()) and x.count("pdsend=") == 1, row[-300:])

# ---- a full store
full = {5: (2, {**DIRS, **AT}, [("pfcutoff", "lfo2", 0, 500), ("pddiv", "seq1g0", 1, 300)], 1)}


def whole(p):
    s = u.store(p)
    return (u.count(p), u.cap(p), u.r8(u.cell(p) + 8)) == (127, 144, 3) and [s.get(i) for i in DIR_IDS] == list(DIRS.values()) and \
        [s.get(i) for i in IDS] == SET16 and [a for a in u.slots(p) if a[2] in IDS] == [(500, 5, 0xEB, 0), (300, 0x4001, 0x182, 1)] and \
        u.vals(p)[1:4] + u.vals(p)[5:] == heard(SET16)[1:4] + heard(SET16)[5:]


tell = lambda p: (u.count(p), u.ours(p), [hex(u.store(p).get(i, -1)) for i in DIR_IDS], u.slots(p), u.vals(p))
u.load(u.project(full))
check("a Slicer pad with eight Directions and the nine settings: 127 of 144, all of them", whole(5), tell(5))
u.load(u.save())
check("...saved and loaded: the same", whole(5), tell(5))
u.screen(2)
u.msg(COPY, 5)
u.msg(PASTE, 9)
check("...copied, pasted on an empty pad: the same, heard in that frame", whole(9) and whole(5), tell(9))
u.msg(PASTE, 0)
check("...on another pad", whole(0), tell(0))
clip = u.clip_save(5)
s = u.clip_load(7, clip)
check("...its .clip on an empty pad: the same", s == 0 and whole(7), (s, tell(7)))
u.steps(6)
u.msg(CUT_, 7, steps=2)
check("...cut: none left, heard so (the one a source moved: a block later)", not u.ours(7) and u.vals(7) == heard(DEF), tell(7))
u.msg(PASTE, 7)
check("...pasted back: the same", whole(7), tell(7))
u.msg(CLR, 7, steps=2)
check("...cleared: none left", not u.ours(7) and u.vals(7) == heard(DEF), tell(7))
u.msg(COPY, 9)
u.show(9)
for k in range(N_SET):
    u.turn(9, k, DEF[k])
check("...every one turned back to its default: heard so", [u.val(9, k) for k in range(N_SET) if k not in (CUT, SYNC)] == [heard(DEF)[k] for k in range(N_SET) if k not in (CUT, SYNC)], tell(9))
x = u.save()
check("...in none of it was an add dropped", not lost, lost[:5])
s = u.clip_load(5, re.sub(rb' (?:pf|pd)[a-z]+="[^"]*"(?=[ /])', lambda m: b"" if m.group(0).split(b"=")[0][1:].decode() in XML else m.group(0),
                          re.sub(rb'<modsource dest="p[fd][^>]*/>', b"", clip)))
u.steps(2)
check("a .clip without them on a pad that has them: none left", s == 0 and not u.ours(5) and u.vals(5) == heard(DEF) and not [a for a in u.slots(5) if a[2] in IDS], (s, tell(5)))

# ---- numbers from elsewhere
wild = {"pfcutoff": -50, "pfres": 70000, "pfmode": 99, "pfilter": -3, "pddiv": 77, "pdfeedback": 5000, "pdsend": -9, "pdtype": 9, "pdtime": 70000}
u.load(u.project({0: (0, wild, [], 0), 1: (0, wild, [(n, "lfo2", 0, 1) for n in XML], 1)}))
want = heard([0, 1000, 3, 0, 16, 1000, 0, 4, 535])
check("a file with numbers out of the range: held to it, with and without a source", u.vals(0) == want and [round(a, 2) for a in u.vals(1)] == want, (u.vals(0), u.vals(1)))
for k, s in enumerate([-50, 70000, 99, -3, 77, 5000, -9, 9, 70000]):
    u.turn(0, k, s)
u.steps(17)
check("...in the store itself (another firmware's hand): the sound's numbers are held too", u.vals(0) == want, (u.vals(0), u.ours(0)))
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
