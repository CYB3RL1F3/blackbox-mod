"""Long streamed samples + Wavetable notes + a new table drawn, whole firmware (fwrig.Sim).
usage (from a built tree): stream.py <nwt> <nstream> <blocks> [draw_at] [starve_from] [starve_len] [gui_every] [cellmode] [secs]
  draw_at: block at which pad (0,3) (a Wavetable pad, not playing) is switched to a new table (-1: never)
  starve_from/len: the disk task gets no pass for len blocks from that block (audio + GUI go on)"""
import re, sys, collections, time, struct, os
sys.path.insert(0, "tests/rigs")
import numpy as np
import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_CODE, UC_HOOK_BLOCK
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R5, UC_ARM_REG_R7, UC_ARM_REG_SP
A = [int(a) for a in sys.argv[1:]]
NWT, NS, NB = A[:3]
DRAW = A[3] if len(A) > 3 else -1
SF = A[4] if len(A) > 4 else -1
SL = A[5] if len(A) > 5 else 0
GE = A[6] if len(A) > 6 else 4
CM = A[7] if len(A) > 7 else 0
SEC = A[8] if len(A) > 8 else 60
DEC = os.environ.get("DEC", "24")          # Hold
t0 = time.time()
MIX = int(os.environ.get("MIX", "0"))     # 1: the owner's full mix (LFO on filter + resonance, FX sends, short RAM samples)
files = {f"s{k}.wav": fwrig.wav16(48000 * SEC, seed=k + 1) for k in range(NS)}
files.update({f"h{k}.wav": fwrig.wav16(24000, seed=10 + k) for k in range(2)})
s = fwrig.Sim(fwrig.IMAGE, True, files)
assert s.ok
e, uc = s.e, s.uc
x = s.save_project()[2].decode()
MODS = ('<modsource dest="dualfilcutoff" src="lfo2" slot="0" amount="600"/>', '<modsource dest="res" src="lfo3" slot="1" amount="400"/>')
def pad(r, c, fname=None, kind="samtempl", extra="", sets=()):
    global x
    m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
    prm = m.group(2)
    for k, v in sets:
        prm = re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
    if MIX:
        for k, v in (("fx1send", 600), ("fx2send", 500), ("dualfilcutoff", -250), ("res", 600), ("lfo2rate", 7), ("lfo3rate", 9)):
            prm = re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
    mods = "".join(f"{m.group(1)}{l}\n" for l in MODS) if MIX else ""
    fn = f"\\\\Kit\\\\{fname}" if fname else ""
    x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="{fn}" type="{kind}">\n{m.group(1)}<params {extra}{prm}/>\n{mods}')
WTC = (0, 1, 2)[:NWT] + ((3,) if NWT else ())
for c in WTC:
    pad(0, c, extra=f'wtwave="{c+1}" wtdecay="{DEC}" wtdetune="12" ', sets=(("polymode", 2), ("envattack", 800)))
for c in range(NS):
    pad(1 + c // 4, c % 4, f"s{c}.wav", "sample", sets=(("cellmode", CM if c % 2 == 0 else 0),))
NSH = 2 if MIX else 0
for c in range(NSH):
    pad(3, c, f"h{c}.wav", "sample")
s.settle(5)
assert s.request_load(x.encode())[0]
J3 = s.call(e.sym["j3_block"])[1]
AREA = J3 + 0x40
def cache():
    d = bytes(uc.mem_read(AREA, 0x40))
    return list(struct.unpack_from("<8b", d, 8)), list(d[16:24])
n = 0
while True:
    assert s.step(gui=True), s.b.crashes
    n += 1
    tb, fr = cache()
    if n > 60 and (not NWT or all(any(tb[i] == c and fr[i] == 8 for i in range(8)) for c in WTC) or n > 400):
        break
print(f"loaded + drawn after {n} steps: cache {cache()} [{time.time()-t0:.0f}s]", flush=True)
# ---- instrumentation
reads = collections.Counter()
orig = s.card.f_read
def fr_():
    reads["n"] += 1; reads["bytes"] += s.e.arg(2); orig()
s.e.stubs[fwrig.F_READ] = fr_
ST = {"obj": None, "calls": [], "partial": 0}
def h_strm(u, a, sz, _):
    sp = u.reg_read(UC_ARM_REG_SP)
    fidx, _l, _r, nfr = struct.unpack("<iIIi", bytes(u.mem_read(sp, 16)))
    pos = u.reg_read(UC_ARM_REG_R2) | (u.reg_read(UC_ARM_REG_R3) << 32)
    ST["obj"] = u.reg_read(UC_ARM_REG_R0)
    ST["calls"].append((fidx, pos, nfr))
uc.hook_add(UC_HOOK_CODE, h_strm, begin=0x08074A00, end=0x08074A00)
def h_part(u, a, sz, _):
    ST["partial"] += 1
uc.hook_add(UC_HOOK_CODE, h_part, begin=0x08074B94, end=0x08074B94)
WR = {"n": 0}
def h_wr(u, a, sz, _):
    WR["n"] += 1
uc.hook_add(UC_HOOK_CODE, h_wr, begin=e.sym["wt_voice_read"] & ~1, end=e.sym["wt_voice_read"] & ~1)
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
nc = {}
cnt = collections.Counter()
def onb(u, a, sz, _):
    k = nc.get((a, sz))
    if k is None:
        k = nc[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
    cnt[s.b.stage] += k
uc.hook_add(UC_HOOK_BLOCK, onb)
uc.ctl_flush_tb()
def ahead():
    """per file in play: frames loaded contiguously ahead of its read position (chunks of 8192 frames)"""
    o = ST["obj"]
    if o is None: return {}
    raw = bytes(uc.mem_read(o, 0x267 * 0x1c + 4))
    have = collections.defaultdict(dict)
    for i in range(0x267):
        ent = raw[i*0x1c:i*0x1c+0x20]
        f, ld = struct.unpack_from("<i", ent, 0x18)[0], ent[0x1f]
        if ld and f >= 0:
            have[f][struct.unpack_from("<I", ent, 0xc)[0]] = struct.unpack_from("<i", ent, 0x14)[0]
    out = {}
    for f, pos, nfr in ST["calls"][-NS*2:]:
        ch, off = pos >> 13, pos & 0x1fff
        a = 0; c = ch
        while c in have.get(f, {}):
            a += min(have[f][c], 8192) - (off if c == ch else 0)
            if have[f][c] < 8192: break
            c += 1
        out[f] = (a, len(have.get(f, {})))
    return out
def und():
    return e.r32(ST["obj"] + 0x8F70) if ST["obj"] else -1
# ---- notes
for c in range(min(NWT, 3)):
    s.pad_msg(0x42, 0, c, 48 + 7 * c, 100)
for c in range(NS):
    s.pad_msg(0x42, 1 + c // 4, c % 4, 60, 100)
def shorts(b):
    if NSH and b % 47 == 0:
        for c in range(NSH):
            s.pad_msg(0x42, 3, c, 60, 100)
PAD03 = fwrig.APP + 0x1840 + 0 * 0xF0 + 3 * 0x30
res = []
drawn_at = None
for b in range(NB):
    if b == DRAW:
        s.call(0x08093ECC, PAD03, 0x18B, 9, on="gui")     # a table not in the cache: drawn by the GUI from here
    shorts(b)
    WR["n"] = 0
    ST["calls"].clear(); cnt.clear(); p0 = ST["partial"]; r0 = reads["n"]
    ok = s.audio_block()
    a_i = cnt["audio"]; cnt.clear()
    starve = SF >= 0 and SF <= b < SF + SL
    if ok and not starve:
        ok = s.disk_step()
    d_i = cnt["disk"] + cnt["audio"]
    g_i = 0
    if ok and (b % GE == 0 or (DRAW >= 0 and b >= DRAW and drawn_at is None)):
        cnt.clear(); ok = s.gui_frame(); g_i = cnt["gui"]
    if not ok:
        print("CRASH", b, s.b.crashes[-3:]); break
    ah = ahead()
    tb, fr = cache()
    if DRAW >= 0 and b >= DRAW and drawn_at is None and 8 in tb and fr[tb.index(8)] == 8:
        drawn_at = b
    wv = WR["n"]; WR["n"] = 0
    if b and wv != res[-1]["wv"]:
        print(f"  blk {b}: wavetable notes read a block {res[-1]['wv']} -> {wv}", flush=True)
    sc = len(ST["calls"]); pos = {f: p for f, p, _ in ST["calls"]}
    if b and sc != res[-1]["sc"]:
        print(f"  blk {b}: streamer calls a block {res[-1]['sc']} -> {sc}  pos {pos}", flush=True)
    res.append(dict(wv=wv, sc=sc, pos=pos, b=b, a=a_i, d=d_i, g=g_i, und=und(), part=ST["partial"] - p0, rd=reads["n"] - r0,
                    ahead=min((v[0] for v in ah.values()), default=-1), starve=starve))
    if b % 25 == 0 or b == NB - 1 or res[-1]["part"] or (len(res) > 1 and res[-1]["und"] != res[-2]["und"]):
        print(f"blk {b}: audio {a_i:,} disk {d_i:,} gui {g_i:,} und {und()} part {res[-1]['part']} reads {reads['n']} "
              f"ahead {ah} {'STARVED' if starve else ''} cache {cache()[0]}/{cache()[1]} [{time.time()-t0:.0f}s]", flush=True)
k0 = [r for r in res if r["pos"]]
if len(k0) > 20:
    f = next(iter(k0[0]["pos"])); ps = [r["pos"].get(f) for r in k0[:20]]
    print("frames read a block (file", f, "):", [ps[i+1]-ps[i] for i in range(19) if ps[i] is not None and ps[i+1] is not None][:6])
top, low = e.r32(fwrig.TOP) & 0xFFFFFFFF, e.r32(fwrig.LOW) & 0xFFFFFFFF
Aa = np.array([r["a"] for r in res]); G = np.array([r["g"] for r in res if r["g"]]); D = np.array([r["d"] for r in res])
GD = [r["g"] for r in res if DRAW >= 0 and r["b"] >= DRAW and (drawn_at is None or r["b"] <= drawn_at) and r["g"]]
mina = min((r["ahead"] for r in res if r["ahead"] >= 0), default=-1)
print(f"SUMMARY mix={MIX} cm={CM} nwt={NWT} ns={NS} draw={DRAW} starve={SF}+{SL}: audio mean {Aa.mean():,.0f} max {Aa.max():,}; disk mean {D.mean():,.0f} max {D.max():,}; "
      f"gui mean {G.mean():,.0f} max {G.max():,}; drawing frames {len(GD)} max {max(GD, default=0):,} sum {sum(GD):,} drawn_at {drawn_at}; "
      f"underruns {res[-1]['und']} partial {sum(r['part'] for r in res)} min ahead {mina} frames; reads {reads['n']}; free {top-low:,}; crashes {len(s.b.crashes)}")
