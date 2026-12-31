"""test_busfast.py part 5: the heavy mix (mpc.py, the 2.5 master-bus profile) for each master setting: per audio block, the
output digest and the instruction count (all, the bus helpers, the lookup). env IMG (image), OUT (json), CONFIGS, NB"""
import re, sys, collections, time, struct, os, json
sys.path.insert(0, "tests/rigs")
import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR
NS = int(sys.argv[1]) if len(sys.argv) > 1 else 8
NPROF = int(sys.argv[2]) if len(sys.argv) > 2 else 2
INS = int(os.environ.get("INS", "0"))
t0 = time.time()
files = {f"s{k}.wav": fwrig.wav16(48000 * 60, seed=k + 1) for k in range(NS)}
files.update({f"h{k}.wav": fwrig.wav16(24000, seed=10 + k) for k in range(2)})
s = fwrig.Sim(os.environ.get("IMG", fwrig.IMAGE), True, files)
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
    for k, v in (("fx1send", 600), ("fx2send", 500), ("dualfilcutoff", -250), ("res", 600), ("lfo2rate", 7), ("lfo3rate", 9)):
        prm = re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
    mods = "".join(f"{m.group(1)}{l}\n" for l in MODS)
    fn = f"\\\\Kit\\\\{fname}" if fname else ""
    x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="{fn}" type="{kind}">\n{m.group(1)}<params {extra}{prm}/>\n{mods}')
for c in range(NS):
    ex = f'insfx="{1 + c % 4}" insmix="700" instrattack="500" instrsustain="-300" ' if INS and c < 4 else ""
    pad(1 + c // 4, c % 4, f"s{c}.wav", "sample", extra=ex)
for c in range(2):
    pad(3, c, f"h{c}.wav", "sample")
s.settle(5)
assert s.request_load(x.encode())[0]
for _ in range(80):
    assert s.step(gui=True), s.b.crashes
print(f"loaded [{time.time()-t0:.0f}s]", flush=True)
SET = 0x24020088 + 0x8C90
def st(pid, v):
    s.setting(SET, pid, v)
# ---- profiler (peak.py's)
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
info = {}
REG = [(0x080617c0, 0x08061844), (0x080c7550, 0x080c7586), (0x08093e9c, 0x08093ecc), (0x0805f5c0, 0x0805f620), (0x0805fd14, 0x0805fd1c)]
LK = (0x08093e9c, 0x08093eb6)
CNT = [0, 0, 0]
def onb(u, a, sz, _):
    if s.b.stage != "audio":
        return
    k = info.get((a, sz))
    if k is None:
        k = info[(a, sz)] = len(list(md.disasm_lite(bytes(uc.mem_read(a, sz)), a))) or 1
    CNT[0] += k
    for lo, hi in REG:
        if lo <= a < hi:
            CNT[1] += k
            if LK[0] <= a < LK[1]:
                CNT[2] += k
            break
uc.hook_add(UC_HOOK_BLOCK, onb)
uc.ctl_flush_tb()
import hashlib
def fire():
    for c in range(NS):
        s.pad_msg(0x42, 1 + c // 4, c % 4, 60, 100)
    for c in range(2):
        s.pad_msg(0x42, 3, c, 60, 100)
MB = s.call(e.sym["master_block"])[1]
RTA = MB + 0x56800 + 0x2D100 if MB else 0
CONF = {
 "base": [],
 "vhs": [(0x1DB, 1)] + [(p, 500) for p in range(0x1DC, 0x1E3)],
 "prism": [(0x1DB, 2)] + [(0x19D + b, 1) for b in range(4)] + [(0x1A1 + b, 700) for b in range(4)] + [(0x1A5, 500), (0x1A6, 500), (0x1A8, 1000)],
 "prism_d4": [(0x1DB, 2)] + [(0x19D + b, 4) for b in range(4)] + [(0x1A1 + b, 700) for b in range(4)] + [(0x1A5, 500), (0x1A6, 500), (0x1A8, 1000)],
 "tape": [(0x1DB, 3)] + [(p, 600) for p in range(0x1C8, 0x1CF)] + [(0x1CF, 2), (0x146, 2), (0x147, 1), (0x143, 1)],
 "comp1": [(0xB4, 1)], "comp2": [(0xB4, 2)], "comp4": [(0xB4, 4)], "comp6": [(0xB4, 6)], "smash": [(0xB4, 7)],
 "comp0": [(0xB4, 0)],
 "clipC": [(0x1B4, 1), (0x1B2, 600)], "clipD": [(0x1B4, 2), (0x1B2, 600)],
 "munchi": [(0x197, 1)], "motion": [(0x197, 2)], "relapse": [(0x197, 3)], "confetti": [(0x197, 4)],
 "rta": "rta",
}
DEFAULT = {0x1DB: 0, 0xB4: None, 0x1B4: 0, 0x197: 0}
DEFAULT[0xB4] = s.setting(SET, 0xB4)
print("defaults comp", DEFAULT[0xB4], "clipper", s.setting(SET, 0x1B4), "dtype", s.setting(SET, 0x197), "mfx", s.setting(SET, 0x1DB), flush=True)
CONF.update({f"comp{k}": [(0xB4, k)] for k in range(8)})
CONF.update({"vhs0": [(0x1DB, 1)], "tape0": [(0x1DB, 3)], "prism0": [(0x1DB, 2)], "clipC0": [(0x1B4, 1)], "clipD0": [(0x1B4, 2)],
             "tape_hi": [(0x1DB, 3)] + [(p, 1000) for p in range(0x1C8, 0x1CF)] + [(0x1CF, 1)],
             "vhs_hi": [(0x1DB, 1)] + [(p, 1000) for p in range(0x1DC, 0x1E3)],
             "prism_d2": [(0x1DB, 2)] + [(0x19D + b, 2 + b % 3) for b in range(4)] + [(0x1A1 + b, 300 + 200 * b) for b in range(4)] + [(0x1A5, 900), (0x1A6, 100), (0x1A8, 400)],
             "smash_clipD_tape": [(0xB4, 7), (0x1B4, 2), (0x1B2, 900), (0x1DB, 3)]})
DEFAULT = {0x1DB: 0, 0xB4: None, 0x1B4: 0, 0x197: 0, 0x1B2: None}
DEFAULT[0xB4] = s.setting(SET, 0xB4)
DEFAULT[0x1B2] = s.setting(SET, 0x1B2)
names = [c for c in os.environ.get("CONFIGS", ",".join(CONF)).split(",") if c]
NB = int(os.environ.get("NB", "12"))
out = {}
for cname in names:
    for k, v in DEFAULT.items():
        st(k, v)
    if CONF[cname] != "rta":
        for k, v in CONF[cname]:
            st(k, v)
    fire()
    rows = []
    for b in range(NB):
        if CONF[cname] == "rta":
            e.w32(RTA, 0x52544131); e.w32(RTA + 4, 48)
        CNT[0] = CNT[1] = CNT[2] = 0
        assert s.audio_block(), s.b.crashes
        rows.append((hashlib.sha256(s.out()).hexdigest()[:16], CNT[0], CNT[1], CNT[2]))
        assert s.disk_step()
        if b % 4 == 0:
            assert s.gui_frame()
    out[cname] = rows
    print(f"=== {cname}: {sum(r[1] for r in rows[2:])/(NB-2):,.0f} instr/block, helpers {sum(r[2] for r in rows[2:])/(NB-2):,.0f}, lookup {sum(r[3] for r in rows[2:])/(NB-2):,.0f}  digest {hashlib.sha256(''.join(r[0] for r in rows).encode()).hexdigest()[:16]} [{time.time()-t0:.0f}s]", flush=True)
json.dump(out, open(os.environ.get("OUT", "/dev/null"), "w"))
