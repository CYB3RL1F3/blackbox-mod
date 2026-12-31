"""Function-by-function profile of the note-start audio block (the owner's mix), shadow call stack.
usage (from a built tree): peak.py <nwt> <ns> <cellmode> <notes_per_wt_pad> <blocks...>
env MIX=1 (default), SEC sample seconds, OUT json path"""
import re, sys, collections, time, struct, os, json
sys.path.insert(0, "tests/rigs")
import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR
A = [int(a) for a in sys.argv[1:]]
NWT, NS, CM, NPN = A[:4]
PB = set(A[4:]) or {0}
MIX = int(os.environ.get("MIX", "1")); SEC = int(os.environ.get("SEC", "60"))
t0 = time.time()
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
    pad(0, c, extra=f'wtwave="{c+1}" wtdecay="24" wtdetune="12" ', sets=(("polymode", 2), ("envattack", 800)))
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
DP = e.r32(0x24002E80) & 0xFFFFFFFF
PEND = int(os.environ.get("POOL_END", "0x1D800"), 16)   # stock DTCM pool end: 0x1D800 up to 2.4, 0x1C800 from 2.5
print("DTCM pool used", hex(DP), f"free to {PEND:#x}:", PEND - DP)
for lo, hi in ((0x20000000, 0x20020000), (0x24000000, 0x24080000), (0x30000000, 0x30048000), (0x38000000, 0x38010000)):
    try:
        mem = bytes(uc.mem_read(lo, hi - lo))
    except Exception as ex:
        print("unmapped", hex(lo), ex); continue
    best = cur = bs = 0; st_ = 0
    for i in range(0, len(mem), 256):
        if mem[i:i+256].count(0) == 256:
            if cur == 0: st_ = i
            cur += 256
            if cur > best: best, bs = cur, st_
        else: cur = 0
    print(f"region {lo:#x}: zero bytes {mem.count(0):,} of {hi-lo:,}; largest zero run {best:,} at {lo+bs:#x}")
print(f"loaded after {n} steps, cache {cache()} [{time.time()-t0:.0f}s]", flush=True)
# ---- profiler
syms = sorted((v & ~1, k) for k, v in e.sym.items() if 0x08000000 <= v < 0x081E0000)
modnames = {a: k for a, k in syms}
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
info = {}
def binfo(a, sz):
    k = info.get((a, sz))
    if k is None:
        ins = list(md.disasm_lite(bytes(uc.mem_read(a, sz)), a))
        last = ins[-1][2] if ins else ""
        k = info[(a, sz)] = (len(ins) or 1, last in ("bl", "blx"), a + sz)
    return k
def fname(a):
    return modnames.get(a) or f"FUN_{a:08x}"
P = dict(on=False, stack=[], prev=None)
EXC = collections.Counter(); INC = collections.Counter(); CALLS = collections.Counter(); EDGE = collections.Counter()
PCH = collections.Counter(); SD = collections.Counter(); SDI = collections.Counter()
def onb(u, a, sz, _):
    if not P["on"] or s.b.stage != "audio":
        return
    st = P["stack"]
    k, _c, _e = binfo(a, sz)
    pv = P["prev"]
    if pv is not None and pv[1] and (u.reg_read(UC_ARM_REG_LR) & ~1) == pv[2]:
        caller = st[-1][0] if st else "root"
        st.append((fname(a), pv[2], u.reg_read(UC_ARM_REG_SP)))
        CALLS[st[-1][0]] += 1; EDGE[(caller, st[-1][0])] += 1
    else:
        for i in range(len(st) - 1, -1, -1):
            if st[i][1] == a:
                del st[i:]
                break
    P["prev"] = (a, _c, _e)
    top = st[-1][0] if st else "root"
    EXC[top] += k
    if a >= 0x080F1E78:
        PCH[a] += k
    for f in set(f for f, _r, _s in st) | {"root"}:
        INC[f] += k
def onr(u, acc, addr, size, val, _):
    if not P["on"] or s.b.stage != "audio":
        return
    st = P["stack"]
    top = st[-1][0] if st else "root"
    SD[top] += 1
    for f in set(f for f, _r, _s in st) | {"root"}:
        SDI[f] += 1
uc.hook_add(UC_HOOK_BLOCK, onb)
uc.hook_add(UC_HOOK_MEM_READ, onr, begin=0xC0000000, end=0xC3FFFFFF)
uc.ctl_flush_tb()
def fire(off=0):
  for c in range(min(NWT, 3)):
    for j in range(NPN):
        s.pad_msg(0x42, 0, c, 48 + 7 * c + (0, 4, 7, 11)[j] + off, 100)
  for c in range(NS):
    s.pad_msg(0x42, 1 + c // 4, c % 4, 60 + off, 100)
  for c in range(NSH):
    s.pad_msg(0x42, 3, c, 60 + off, 100)
fire()
REF = [int(v) for v in os.environ.get("REFIRE", "").split(",") if v]
FILLS = []
def hf(u, a, sz, _):
    if P["on"] and s.b.stage == "audio":
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
        FILLS.append((hex(u.reg_read(UC_ARM_REG_R0)), u.reg_read(UC_ARM_REG_R1), P["stack"][-2][0] if len(P["stack"]) > 1 else "?", P["stack"][-3][0] if len(P["stack"]) > 2 else "?"))
from unicorn import UC_HOOK_CODE
uc.hook_add(UC_HOOK_CODE, hf, begin=0x0805f614, end=0x0805f614)
out = {}
for b in range(max(PB) + 1):
    for c_ in (EXC, INC, CALLS, EDGE, SD, SDI, PCH):
        c_.clear()
    if b in REF:
        fire(12 if REF.index(b) % 2 == 0 else 0)
    FILLS.clear()
    P["stack"] = []; P["prev"] = None; P["on"] = b in PB
    assert s.audio_block(), s.b.crashes
    P["on"] = False
    assert s.disk_step()
    if b % 4 == 0:
        assert s.gui_frame()
    if b in PB:
        tot = INC["root"]
        print(f"=== block {b}: audio {tot:,} instructions, SDRAM reads {SDI['root']:,} [{time.time()-t0:.0f}s]")
        print("  fills", FILLS)
        print("  inclusive (top 45):")
        for f, v in INC.most_common(int(os.environ.get('TOPN', '46'))):
            if f != "root":
                print(f"   {v:9,} incl {EXC[f]:9,} excl  calls {CALLS[f]:5}  sdram {SDI[f]:7,}  {f}")
        out[b] = dict(inc=dict(INC), exc=dict(EXC), calls=dict(CALLS), edge={f"{a}->{b_}": v for (a, b_), v in EDGE.items()},
                      sd=dict(SD), sdi=dict(SDI), pch={hex(a): v for a, v in PCH.items()})
json.dump(out, open(os.environ.get("OUT", "/dev/null"), "w"))
