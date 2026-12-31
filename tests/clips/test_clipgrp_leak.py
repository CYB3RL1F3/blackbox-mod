"""Many .clipgrps loaded in a row while the pads play: nothing piles up (clipgrp.c). Whole firmware (clipgrprig.py), the transport on.
Three grids in turn: 11 pads with 6 LIVE REC takes and 2 zones, the same with other WAVs, 3 takes and the pads one place further, 16 empty ones.

  After each round of three: the heap's top and the permanent memory, the sources registered, the streamer's records and its buffers
  (none of a source that is gone), the open files and the zones are what they were after the same grid in the round before (the
  first round fills stock's own lists); the LIVE REC lanes are the takes there are now.
Argument: how many (21). Written to catch: the takes' texts not freed, the lanes of the old grid kept.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from clipgrprig import *   # noqa: F401,F403
import clipgrprig as G
import cliprig as K

G.need("test_clipgrp_leak")
N = int(sys.argv[1]) if len(sys.argv) > 1 else 21
s.card.files.update({f"l{i}.wav": fwrig.wav16(48000 * 20, seed=30 + i) for i in range(2)})
X = project(BOOTED, [((0, 0), 0xC8), ((0, 0), 0x11), ((1, 0), 0x11), ((1, 1), 0xC8), ((1, 2), 0xC8), ((2, 0), 0x11)], 0x20, cc=False).decode()
load(X.encode())
s.settle(20)
st, P0 = G.gsave("p")
assert st == OK
c0 = [K.setp(c, samtrigtype=0) for c in G.cells(P0)]
A = G.wrap([c.replace("s.wav", "l0.wav") for c in c0])
moved = [G.at_rc(c0[(i + 1) % 16], ALLP[i]).replace("s.wav", "l1.wav") for i in range(16)]
B = G.wrap([re.sub(r'<modsource [^>]*src="lv[^>]*/>\s*', "", c) if i in (3, 4) else c for i, c in enumerate(moved)]
           + [c.replace('asssrccol="1"', 'asssrccol="0"') for c in c0[16:]])
GRIDS = {"A": A, "B": B, "empty": G.none_of(P0)}
takes = {n: len(re.findall(rb'src="lv[^"]{20}', d)) for n, d in GRIDS.items()}
sounds = {n: [rc for rc, c in zip(ALLP, G.cells(d)) if 'type="sample"' in c] for n, d in GRIDS.items()}
REG, STRM = w32(ENG + 0xA684), [None]
h = uc.hook_add(UC_HOOK_CODE, lambda u, a, z, d: STRM.__setitem__(0, u.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF), begin=0x08074A00, end=0x08074A00)
uc.ctl_flush_tb()
K.play()
step(4)
note((1, 3))
step(4)
uc.hook_del(h)
uc.ctl_flush_tb()
assert STRM[0]


def now():
    top, low = K.mem()
    reg = []
    for i in range(700):
        if not s.call(0x0804BDB0, REG, i, SCR + 0x700, SCR + 0x704)[1] & 0xFF:
            break
        reg.append(w32(SCR + 0x704))
    recs = w32(STRM[0] + 0x4348)
    raw = bytes(uc.mem_read(STRM[0], 0x267 * 0x1C + 0x20))
    held = [struct.unpack_from("<I", raw, i * 0x1C + 0x18)[0] for i in range(0x267) if raw[i * 0x1C + 0x1F]]
    return dict(top=top, low=low, sources=len(reg), records=sum(e.r8(recs + i * 0x170 + 0x2C) != 0 for i in range(0x240)), files=len(s.card.fil),
                zones=len(K.zones()), stray=sum(q not in reg for q in held), lanes=sum(1 for v in K.lane_states() if v))


last, bad, names = {}, [], list(GRIDS)
for i in range(N):
    n = names[i % 3]
    r = G.gload(GRIDS[n])
    if r["status"] != OK:
        bad.append((i, n, G.STAT[r["status"]]))
        break
    for rc in sounds[n][i % 2::2]:                        # half of the pads play when the next grid comes
        note(rc)
    step(6)
    a = now()
    if (i >= 6 and last[n] != a) or a["stray"] or a["lanes"] != takes[n] or a["zones"] != (0 if n == "empty" else 2):
        bad.append((i, n, a, last.get(n), takes[n]))
    last[n] = a
print("  ", last)
check(f"{N} loads in a row over pads that play: memory, sources, streams, files, zones and lanes as after the round before", not bad and set(takes.values()) == {6, 0, 4} , (bad[:3], takes))
check("the empty grid holds nothing", last["empty"]["sources"] == 0 and last["empty"]["files"] == 0 and last["empty"]["records"] == 0, last["empty"])
check("no crash", not s.b.crashes, s.b.crashes)
K.finish_file("test_clipgrp_leak")
