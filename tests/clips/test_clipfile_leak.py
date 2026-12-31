"""Many .clips loaded in a row over one pad, four others playing, the transport on: nothing piles up (clipfile.c).
Whole firmware (cliprig.py). The 7 kinds in turn, three WAVs, with no take, one or two; four in five over the playing pad,
the fifth while its note still waits for the bar.

  After each round of 7: the heap's top and the permanent memory, the sources registered and the pad's own among them, the
  streamer's records and its buffers (none of a source that is gone), the open files and the zones are what they were for
  the same kind in the first round; the LIVE REC lanes are the takes there are now.
Argument: how many (28; 200 was run for the release). Mutation caught: the lanes not settled after a load.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from cliprig import *   # noqa: F401,F403
import cliprig as K

if not HAVE:
    check("the firmware can load a .clip", False, "no sl_load / cf_tick")
    K.finish_file("test_clipfile_leak")
N = int(sys.argv[1]) if len(sys.argv) > 1 else 28
T = (2, 1)
for i in range(3):
    s.card.files[f"l{i}.wav"] = fwrig.wav16(48000 * 20, seed=30 + i)
X = project(BOOTED, [((0, 0), 0xC8), ((1, 0), 0x11)], 0x20, cc=False).decode()
for rc in ((0, 0), (0, 3), (1, 2)):
    X = K.cellsub(X, rc, lambda c: K.setp(c, loopmode=1, loopmodes=1, samtrigtype=0, samlen=24000, loopend=24000))
load(X.encode())
s.settle(20)
KIND = {}
for rc, k in PADS.items():
    KIND.setdefault(k, rc)
CL = {k: K.setp(re.sub(rb"<modsource [^>]*/>\s*", b"", K.save(rc, k)[1]), samtrigtype=0, loopmode=1, loopmodes=1,
                **({} if k in ("Clip", "Slicer", "Multi") else dict(samlen=900000, loopend=900000))) for k, rc in KIND.items()}
REG, STRM = w32(ENG + 0xA684), [None]
h = uc.hook_add(UC_HOOK_CODE, lambda u, a, z, d: STRM.__setitem__(0, u.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF),
                begin=0x08074A00, end=0x08074A00)        # the streamer's step: its object
uc.ctl_flush_tb()
K.play()
for rc in ((0, 0), (0, 3), (1, 0), (1, 2)):
    note(rc)
step(6)
uc.hook_del(h)
uc.ctl_flush_tb()
assert STRM[0]


def registry():
    """the sources the streamer knows: [(pad, source)]"""
    out = []
    for i in range(700):
        if not s.call(0x0804BDB0, REG, i, SCR + 0x700, SCR + 0x704)[1] & 0xFF:
            break
        out.append((w32(SCR + 0x700), w32(SCR + 0x704)))
    return out


def now():
    top, low = K.mem()
    reg, recs = registry(), w32(STRM[0] + 0x4348)
    raw = bytes(uc.mem_read(STRM[0], 0x267 * 0x1C + 0x20))
    held = [struct.unpack_from("<I", raw, i * 0x1C + 0x18)[0] for i in range(0x267) if raw[i * 0x1C + 0x1F]]
    live = {q for _, q in reg}
    return dict(top=top, low=low, sources=len(reg), mine=sum(p == (T[0] << 8 | T[1]) for p, _ in reg),
                records=sum(e.r8(recs + i * 0x170 + 0x2C) != 0 for i in range(0x240)), files=len(s.card.fil), zones=len(K.zones()),
                stray=sum(q not in live for q in held)), sum(1 for v in K.lane_states() if v)


first, bad, kinds = {}, [], list(CL)
for i in range(N):
    k = kinds[i % 7]
    c, takes = CL[k].replace(b"s.wav", b"l%d.wav" % (i % 3)), 0
    for t, yes in ((0x11, i % 3 != 2), (0xC8, i % 4 == 1)):
        if yes:
            c, takes = K.with_take(c, t), takes + 1
    r = K.load_clip(T, c)
    if r["status"] != OK:
        bad.append((i, k, STAT[r["status"]]))
        break
    if i % 5 != 4:
        note(T)
    step(4)
    if i < 7 or i % 7 == (i // 7) % 7 or i >= N - 2:     # one of each round, another kind each time
        a, n = now()
        if first.setdefault(k, a) != a or a["stray"] or n != 2 + takes:
            bad.append((i, k, a, first[k], ("lanes", n, 2 + takes)))
check(f"{N} loads in a row: memory, sources, streams, files, zones and lanes as after the first of each kind", not bad and len(first) == 7,
      bad[:4])
one = [a for a in first.values()]
check("... and the same for the 7 kinds but for the pad's own source and zones",
      len({(a["top"], a["low"], a["sources"] - a["mine"], a["files"] - a["mine"], a["records"] - a["mine"]) for a in one}) == 1, first)
check("no crash", not s.b.crashes, s.b.crashes)
K.finish_file("test_clipfile_leak")
