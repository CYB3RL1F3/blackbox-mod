"""A pad saved as a .clip file and read back (clipfile.c, fragxml.c, through saveload.c). Whole firmware
(cliprig.py: a project with a pad of every kind), the disk task's command, bank 2 live.

  file    the pad's cell and its zones, nothing else: every setting of the pad, CYBERBOX's defaults too, with its value;
          MOD slots, slices and their Directions, LIVE REC takes; a WAV by its whole path (a recording of the project,
          ".\\rc1.wav", is "Presets\\<project>\\rc1.wav"); the pad's FX 3 / FX 4 sends (kept in the FX cells, fx34.c)
  round   each of 12 pads saved, loaded over another pad, saved again: the same bytes; the pad's settings, MOD slots,
          slices, name, zones and FX 3 / FX 4 sends are the first one's; every other pad's untouched; the heap's top back
          where it was. No sends in the file: 0; out of range: the nearest
  bad     what is not a .clip is refused (SL_E_BAD) and the pad kept: empty, cut, no XML, a whole preset.xml renamed, two pads, a
          sequence's cell, another layer, a pad with nothing on it, a zone without a name; no such file: SL_E_CARD
  wav     a WAV that is not on the card: SL_E_WAV, its name, how many others; the card's own error: SL_E_CARD. 20 refusals
          of a clip with takes keep no lane, chunk or heap, and the next good clip has its takes
  zones   a Multisample with more zones than the project has free slots and the pad's own: SL_E_ZONES, the pad kept; with
          just enough: loaded
The replacement as it sounds: test_clipfile_play.py, test_clipfile_start.py, test_clipfile_seq.py; many in a row:
test_clipfile_leak.py; a project load, Pack or Clean in the middle of one: test_clipfile_race.py.
Mutations run on this file, each caught by a check named here: one setting left out of the file (file), the pad's path kept
as the project has it (file), the FX 3 / FX 4 sends not set by a load (round), the WAVs looked for after the takes were read (wav), the lanes not given back on a refusal
(zones), a preset.xml taken for its first pad (bad), the zones not counted (zones).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from cliprig import *   # noqa: F401,F403
import cliprig as K

if not HAVE:
    check("the firmware can save and load a .clip", False, "no sl_load / cf_tick")
    K.finish_file("test_clipfile")

REC = (3, 1)
T = (2, 3)                       # an empty pad
BASE_LANES = [((0, 0), 0xC8), ((0, 0), 0x11), ((1, 0), 0x11), ((0, 3), 0xC8)]
X = project(BOOTED, BASE_LANES, 0x20, cc=False).decode()
X = K.cellsub(X, REC, lambda c: c.replace('filename="" type="samtempl"', r'filename=".\rc1.wav" type="sample"'))
X = K.cellsub(X, (0, 3), lambda c: c.replace("<params ", '<params slicedir0="6" slicedir2="1" ', 1))
s.card.files["rc1.wav"] = fwrig.wav16(24000, seed=9)
load(X.encode())
s.settle(30)
ALL = dict(PADS)
ALL[REC] = "Recording"


def sends(rc):
    """the pad's FX 3 and FX 4 sends: rows 3 and 4 of the FX cells, a setting per pad"""
    p = s.call(sym("fx34_send_id"), pidx(rc))[1]
    return tuple(K.store_dump(K.APP + 0x2FC0 + 0x18 * r)[1][p] for r in (3, 4))


def set_sends(rc, a, b):
    s.call(sym("fx34_send_set"), pidx(rc), 0, a), s.call(sym("fx34_send_set"), pidx(rc), 1, b)


for i, rc in enumerate(sorted(ALL)):              # each pad its own two; (0, 0) has none
    set_sends(rc, 83 * i, 1000 - 77 * i if i else 0)


def names_of(ent):
    out = {}
    for i, v in ent.items():
        ok, a = s.call(0x0808E33C, i, on="gui")
        if a & 0xFFFFFFFF:
            out.setdefault(K.cstr(a & 0xFFFFFFFF).decode(), v)
    return out


def params_of(cell_text):
    return dict(re.findall(r'(\w+)="([^"]*)"', re.search(r"<params ([^>]*)/>", cell_text).group(1)))


# ------------------------------------------------------------------------------------------------ file
clips = {}
bad_file = []
for rc, kind in sorted(ALL.items()):
    st, d = K.save(rc, kind)
    if st != OK or not d:
        bad_file.append((kind, STAT[st]))
        continue
    clips[(kind, rc)] = d
    t = d.decode("utf-8-sig")
    c = K.cell_dump(K.pad_cell(rc))
    z = K.zones(rc)
    cells = re.findall(r"<cell .*?</cell>", t, re.S)
    if len(cells) != 1 + len(z) or not re.match(r'<cell row="0" column="0" layer="0" ', cells[0]):
        bad_file.append((kind, "cells", len(cells)))
    p, want = params_of(cells[0]), names_of(c["ent"])
    miss = {n: (v, p.get(n)) for n, v in want.items() if p.get(n) != str(v)}
    if miss or len(p) != len(want):
        bad_file.append((kind, "settings", dict(list(miss.items())[:4]), len(p), len(want)))
    ms = re.findall(r'<modsource dest="(\w+)" src="([^"]*)"[^>]*slot="(\d+)" amount="(-?\d+)"', cells[0])
    if [(int(sl), int(am)) for _, _, sl, am in ms] != [(m[3], m[0]) for m in c["mods"]]:
        bad_file.append((kind, "MOD slots", ms))
    fx = re.match(r'<cell [^>]*? fx3send="(\d+)" fx4send="(\d+)"[ >]', cells[0])
    if not fx or tuple(map(int, fx.groups())) != sends(rc) or t.count("fx3send=") != 1:
        bad_file.append((kind, "FX 3 / FX 4 sends", sends(rc), cells[0][:120]))
    lv = [src for _, src, _, _ in ms if src.startswith("lv") and len(src) > 20]
    if len(lv) != sum(1 for r_, _ in BASE_LANES if r_ == rc):
        bad_file.append((kind, "takes", lv))
    if [int(v) for v in re.findall(r'<slice pos="(\d+)"', cells[0])] != c["slices"]:
        bad_file.append((kind, "slices"))
    for (i, nm, ent), zc in zip(z, cells[1:]):
        q = params_of(zc)
        w = names_of(ent)
        w["asssrcrow"] = w["asssrccol"] = 0
        if q != {n: str(v) for n, v in w.items()} or 'type="asset"' not in zc:
            bad_file.append((kind, "zone", q, w))
check(f"file: {len(clips)} pads, every setting, MOD slot, take, slice, zone and send of each in it", not bad_file and len(clips) == 12, bad_file)
slicer = clips[("Slicer", (0, 3))].decode("utf-8-sig")
check("file: the slices' Directions", 'slicedir0="6"' in slicer and 'slicedir2="1"' in slicer and slicer.count("<slice ") == 16)
rec = clips[("Recording", REC)].decode("utf-8-sig")
nm = re.search(r'filename="([^"]*)"', rec).group(1)
check(f"file: a recording by its whole path ({nm})", re.fullmatch(r"\\*Presets\\+Boot\\+rc1\.wav", nm) is not None, nm)
check("file: no name in it starts with '.'", not any(re.search(rb'filename="\.', d) for d in clips.values()))
check("file: an empty pad and the record page's are refused",
      K.save((3, 3))[0] == BAD and K.save((3, 0))[0] == BAD)

# ------------------------------------------------------------------------------------------------ round
bad_round, m0 = [], None
others = {rc: K.cell_dump(K.pad_cell(rc)) for rc in ALL}
sends0 = {rc: sends(rc) for rc in ALL}
set_sends(T, 555, 444)
for (kind, rc), d in clips.items():
    r = K.load_clip(T, d)
    step(3)                                       # the takes' lanes are claimed in the frame after the cell is in place
    if r["status"] != OK:
        bad_round.append((kind, STAT[r["status"]]))
        continue
    a, b = K.cell_dump(K.pad_cell(T)), others[rc]
    for k in ("type", "ent", "slices", "name"):
        if a[k] != b[k]:
            bad_round.append((kind, k, a[k] if k != "ent" else {hex(i): (v, a[k].get(i)) for i, v in b[k].items() if a[k].get(i) != v}))
    if [(m[0], m[2], m[3]) for m in a["mods"]] != [(m[0], m[2], m[3]) for m in b["mods"]]:
        bad_round.append((kind, "MOD slots", a["mods"]))
    if sorted((n, {k: v for k, v in q.items() if k not in (0xE8, 0xE9)}) for _, n, q in K.zones(T)) != \
            sorted((n, {k: v for k, v in q.items() if k not in (0xE8, 0xE9)}) for _, n, q in K.zones(rc)):
        bad_round.append((kind, "zones"))
    if sends(T) != sends0[rc]:
        bad_round.append((kind, "FX 3 / FX 4 sends", sends(T), sends0[rc]))
    st, d2 = K.save(T, "again")
    if d2 != d:
        bad_round.append((kind, "saved again", STAT[st], len(d), d2 and len(d2)))
    top = K.mem()[0]
    if m0 is not None and top < m0 - 0x8000:      # (a Wavetable pad's table is in the heap while it is on T)
        bad_round.append((kind, "heap", hex(top), hex(m0)))
    m0 = m0 or top
check("round: save, load over another pad, save again: the same bytes, the same pad", not bad_round, bad_round)
now = {rc: K.cell_dump(K.pad_cell(rc)) for rc in ALL}
check("round: every other pad's cell untouched", now == others, [ALL[rc] for rc in ALL if now[rc] != others[rc]])
got = {}
for w, a in (("none", b""), ("out of range", b' fx3send="-5" fx4send="99999"'), ("no number", b' fx3send="abc" fx4send="7"')):
    set_sends(T, 555, 444)
    r = K.load_clip(T, re.sub(rb' fx3send="\d+" fx4send="\d+"', a, clips[("Slicer", (2, 1))]))
    got[w] = STAT[r["status"]], sends(T)
check("round: a file without the FX 3 / FX 4 sends: 0; out of range: the nearest", got ==
      {"none": ("OK", (0, 0)), "out of range": ("OK", (0, 1000)), "no number": ("OK", (0, 7))}, got)
check("round: every other pad's FX 3 / FX 4 sends untouched", {rc: sends(rc) for rc in ALL} == sends0)
check("round: the project is marked as changed", e.r8(K.APP + 0x8CC4) == 1)

# ------------------------------------------------------------------------------------------------ bad
good = clips[("Sample", (0, 0))]
txt = good.decode("utf-8-sig")
one = re.search(r"<cell .*</cell>", txt, re.S).group(0)
wrap = lambda b: b"\xef\xbb\xbf" + ('<?xml version="1.0" encoding="UTF-8"?>\n<document>\n<session version="2">\n' + b   # noqa: E731
                                    + "\n</session>\n</document>\n").encode()
SEQC = re.search(r'<cell row="0" column="0" layer="1" .*?</cell>', X, re.S).group(0)
multi = clips[("Multi", (0, 1))]
BADS = {"empty": b"", "cut in the settings": good[:len(good) // 2], "cut at the end": good[:-30], "no XML": bytes(range(256)) * 8,
        "text": b"hello, no markup here", "a preset.xml": X.encode(), "two pads": wrap(one + one),
        "a sequence": wrap(SEQC), "the pad and a sequence": wrap(one + SEQC), "nothing in the session": wrap(""),
        "layer 1": wrap(one.replace('layer="0"', 'layer="1"')), "an empty pad": wrap(one.replace('type="sample"', 'type="samtempl"')
                                                                                     .replace("\\\\Kit\\\\s.wav", "")),
        "a Sample pad without a WAV": wrap(one.replace("\\\\Kit\\\\s.wav", "")), "no type": wrap(one.replace(' type="sample"', "")),
        "another element first": wrap("<other/>" + one), "a zone without a name": multi.replace(rb"\\Kit\\m2.wav", b""),
        "no session": b"<document>" + one.encode() + b"</document>",
        **{f"Output {v}": K.setp(good, outputbus=v) for v in (-1, 9, 100, 0x7FFFFFFF)}}   # stock's table has 9: a read past it
K.load_clip(T, clips[("Multi", (0, 1))])
step(4)
set_sends(T, 321, 123)
keep, kz, kl, km = K.cell_dump(K.pad_cell(T)), K.zones(), K.lane_states(), K.mem()
res = {}
for n, d in BADS.items():
    res[n] = STAT[K.load_clip(T, d)["status"]]
    step(2)
check("bad: " + ", ".join(res) + ": refused as no .clip", set(res.values()) == {"BAD"}, {n: v for n, v in res.items() if v != "BAD"})
r = K.load_clip(T, None, "nothere.clip")
check("bad: no such file: the card", r["status"] == CARD, r)
check("bad: the pad, the zones, the lanes and the heap as before",
      (K.cell_dump(K.pad_cell(T)), K.zones(), K.lane_states(), K.mem(), sends(T)) == (keep, kz, kl, km, (321, 123)),
      (K.lane_states(), kl, K.mem(), km))

# ------------------------------------------------------------------------------------------------ wav
ev = [(3 * i, 0.001 * (i % 700)) for i in range(4000)]
BIG = take_name([0x20, 16] + varint(0) + varint(12000) + varint(len(ev)) + events(ev))
gone = lambda d: d.replace(rb"\\Kit\\s.wav", rb"\\Kit\\gone.wav")   # noqa: E731
plain = clips[("Slicer", (2, 1))]
two = K.with_take(K.with_take(plain, 0x11), 0x62)                    # two takes
big = K.with_take(plain, 0x11, BIG)
bad_wav = []
for what, d in (("two small takes", two), ("a take of 4,000 points", big)):
    lanes, m = K.lane_states(), K.mem()
    for i in range(20):
        r = K.load_clip(T, gone(d))
        if r["status"] != WAV or not r["name"].endswith(b"\\Kit\\\\gone.wav") or r["more"]:
            bad_wav.append((what, i, r))
        step(2)
    if K.lane_states() != lanes:
        bad_wav.append((what, "lanes", lanes, K.lane_states()))
    if K.mem()[0] != m[0]:
        bad_wav.append((what, "heap", m, K.mem()))
check("wav: 40 refusals with takes in the file: the WAV named, no lane, no heap kept", not bad_wav, bad_wav[:4])
check("wav: ... and the pad as it was", K.cell_dump(K.pad_cell(T)) == keep)
r = K.load_clip(T, two)
step(3)
st, d2 = K.save(T, "takes")
check("wav: the next good clip has its two takes", r["status"] == OK and d2 == two, (r, d2 and re.findall(rb'src="(lv.{0,12})', d2)))
r = K.load_clip(T, multi.replace(b"m1.wav", b"g1.wav").replace(b"m2.wav", b"g2.wav"))
check("wav: a Multisample's two zones gone: the first named, one other", r["status"] == WAV and r["name"].endswith(b"g1.wav") and r["more"] == 1, r)
r = K.load_clip(T, multi.replace(b"m2.wav", b"g2.wav"))
check("wav: its second zone gone: that one named", r["status"] == WAV and r["name"].endswith(b"g2.wav") and r["more"] == 0, r)
fs = e.stubs[fwrig.F_STAT]
e.stubs[fwrig.F_STAT] = lambda: e.ret(1)
r = K.load_clip(T, two)
e.stubs[fwrig.F_STAT] = fs
check("wav: the card does not answer: said so, not that the WAV is gone", r["status"] == CARD, r)

# ------------------------------------------------------------------------------------------------ zones
K.load_clip(T, two)
step(3)
free = [i for i in range(0x240) if i not in {z[0] for z in K.zones()}]
uc.mem_write(SCR + 0xB00, b"\\Kit\\m1.wav\0")


def fill(i):                                      # a zone of pad (3, 3): its name and place
    a = K.APP + 0x3078 + i * 0x28
    tcall(0x0804607C, a + 0x10, SCR + 0xB00)
    s.setting(a, 0xE8, 3), s.setting(a, 0xE9, 3)


for i in free[:-1]:
    fill(i)
keep, lanes, kz = K.cell_dump(K.pad_cell(T)), K.lane_states(), K.zones()
mt = K.with_take(multi, 0x62)
rs = []
for _ in range(16):
    rs.append(K.load_clip(T, mt)["status"])
    step(2)
check("zones: 1 slot free, 2 wanted: refused 16 times, the pad, its takes, the zones and the lanes kept",
      set(rs) == {ZONES} and (K.cell_dump(K.pad_cell(T)), K.lane_states(), K.zones()) == (keep, lanes, kz),
      ([STAT[v] for v in rs], K.lane_states(), lanes))
a = K.APP + 0x3078 + free[0] * 0x28               # one more free: just enough
tcall(0x08046034, a + 0x10)
r1 = K.load_clip(T, mt)["status"]
step(3)
z1 = len(K.zones(T))
fill(free[-1]) if not K.cstr(w32(K.APP + 0x3088 + free[-1] * 0x28)) else None
r2 = K.load_clip(T, mt)["status"]                 # no slot free but the pad's own two
step(3)
check("zones: 2 free: loaded; none free, the pad's own two: loaded", (r1, r2, z1, len(K.zones(T))) == (OK, OK, 2, 2),
      (STAT[r1], STAT[r2], z1, len(K.zones(T))))
check("no crash", not s.b.crashes, s.b.crashes)
K.finish_file("test_clipfile")
