"""Main+'s filter and delay not in use (Filter Off or not there, Send 0, no slot on one of the nine, no repeat sounding): the audio task
runs CYBER2.8's instructions or fewer, block by block, idle and with notes, with Inserts and live Inputs too. Whole firmware, noise
at power-on, sixteen pads of the six kinds, the same hands and the same length of file for all:
- never touched; Main+ opened; settings held in the project, none in use; all nine there at their defaults (their entries go: the
  pads' lists are 2.8's again); Filter On and Send 50 % with notes, then put back, after the last repeat;
- a frame of the screens the same way (32 of each: every pad's turn, twice);
- the sound is 2.8's own, bit for bit, idle and with notes, in every one of these states (off, the two are not there at all).
The numbers and the sums below are 2.8's: this script on its shipped tree (python test_padfx_zero.py pin)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import pickle

import numpy as np

from padfxrig import *

SCREENS = {"pads": 2, "sequences": 0x14, "mixer": 0x2E, "a pad's Main": 0x18}
# CYBER2.8: 32 blocks idle, 32 from a chord of eight pads on, the highest block; 32 frames of each screen
WAS = {
    0: (([54161, 54161, 54161, 54161, 54161, 54161, 54161, 53831, 53831, 54161, 54161, 54161, 54161, 53831, 53831, 54161, 54161, 54161, 54157, 54159,
           54157, 54159, 54159, 53829, 53829, 54159, 54159, 54159, 54159, 53829, 53829, 54159],
         [123715, 92123, 91867, 91685, 91899, 91897, 91613, 91569, 91567, 91739, 91872, 91897, 91902, 91302, 91587, 91919, 91632, 91917, 91919, 91632,
           91917, 91919, 91917, 91303, 91589, 91917, 91633, 91926, 91915, 92977, 94389, 94645]),
        {'pads': (373438, 11839), 'sequences': (425992, 13334), 'mixer': (545657, 46669), "a pad's Main": (1023772, 444464)}),
    1: (([80063, 76918, 76912, 76912, 79659, 79455, 80054, 76586, 76585, 76984, 76918, 76918, 76910, 78506, 78514, 76912, 80118, 76980, 76926, 76912,
           79608, 79400, 80143, 76600, 76585, 76910, 76915, 76915, 76910, 78504, 78512, 76946],
         [147535, 112891, 112666, 112447, 115459, 115232, 115580, 112401, 112399, 112525, 112640, 112702, 112700, 113988, 114281, 112681, 115628,
           112685, 112681, 112437, 115416, 115171, 115929, 112182, 112394, 112723, 112435, 112727, 112714, 115712, 117147, 115499]),
        {'pads': (373438, 11839), 'sequences': (425992, 13334), 'mixer': (575070, 48118), "a pad's Main": (1023772, 444464)}),
}
# CYBER2.8's sound: the sums of the 32 blocks idle, of the 32 with the chord
SOUND = {0: ("fa43239bcee7b97c", "a0b723a91191a0b6"), 1: ("9b4867a7d035986b", "066f2ca6aec189ee")}
KIND = [{"cellmode": 0}, {"cellmode": 1}, {"cellmode": 2}, {"cellmode": 3}, {"cellmode": 0, "oscshape": 1}, {"cellmode": 0, "wtwave": 5}]
HELD = {"pfcutoff": 400, "pfres": 300, "pfmode": 1, "pfilter": 0, "pddiv": 13, "pdfeedback": 700, "pdsend": 0, "pdtype": 3, "pdtime": 100}
REST = dict(zip(XML, DEF))
ALL = tuple(range(16))
INBUS = 0x2405F154                               # the engine's input bus (test_insert.py)
TAB0 = 0x12F                                     # src/pads/page2.c TAB_ID0


# slots on settings that switch nothing on, the pads off: (their slots, how many pads, instructions over 2.8's at most: a block on
# average, one block: those the source needs to go on by itself, so that it is where it would be once they are on - LFO 2 / 3 a step
# a block and a pad's settings read, a note's own while it sounds, latched on a Clip or Slicer pad too as it may be a Sample pad when they
# are read next; the screens' frames that are over 2.8's, on average, one: 80 slots
# in the pads' lists, which the Mixer reads, and each of those pads looked at, padfx.c pf_moved)
SLOTS = {
    "an LFO 2 slot": ([("pfcutoff", "lfo2", 0, 800)], 1, 279, 313, {}),
    "an LFO 2 slot on each pad": ([("pfcutoff", "lfo2", 0, 800)], 16, 989, 1035, {}),
    "five other slots on each pad": ([("pfcutoff", "env1", 0, 800), ("pfcutoff", "modwheel", 1, 300), ("pfres", "lfo1", 0, 500), ("pdfeedback", "env1", 0, 300),
                                      ("pdtime", "mod4", 0, 300)], 16, 456, 593, {"mixer": (553, 814), "a pad's Main": (0, 245)}),
}


# the same LFO 2 on a setting of stock's too (Level), which keeps it running: over Level's slot alone, the same way. One project for
# the two, as the LFO turns from the load on: without Cutoff's slots, they are taken off after it
LEVEL, ALONE = ("gaindb", "lfo2", 0, 600), "LFO 2 on Level of each pad"
BOTH = {ALONE: ([LEVEL, ("pfcutoff", "lfo2", 0, 800)], 16), "...and on Cutoff": ([LEVEL, ("pfcutoff", "lfo2", 0, 800)], 16)}


def pads(state, fx):
    at = {"held": HELD, "at their defaults": REST}.get(state, {})
    out = {}
    for p in ALL:
        k = dict(KIND[p % 6])
        mode = k.pop("cellmode")
        if fx:
            k |= {"insfx": 1 + p % 10} if p % 4 else {}
            k |= {"insinput": 1 + p % 3} if p % 3 == 0 else {}
        sl, many = {**SLOTS, **BOTH}.get(state, ([], 0))[:2]
        out[p] = (mode, {"samtrigtype": 1, "polymode": 2, **k, **at}, sl if many == 16 or many and p == 3 else [], None if "oscshape" in k or "wtwave" in k else p & 3)
    return out


def life(state, fx):
    u = Unit()
    s = u.s
    u.e.stubs.pop(u.sym.get("pfx_tick", 0) & ~1, None)
    x = u.project(pads(state, fx))
    u.load(x + " " * (120000 - len(x)))
    if state in BOTH:
        two = [p for p in ALL if u.slots(p)[1][2] == IDS[CUT] and u.slots(p)[0][1] == u.slots(p)[1][1]]     # (four hold a take's Level)
        assert len(two) >= 12, [u.slots(p) for p in ALL]
        for p in two if state == ALONE else ():
            u.uc.mem_write(u.cell(p) + 0x14, struct.pack("<H", 1))
    new = "pf_ensure" in u.sym
    noise = [x.tobytes() for x in np.random.default_rng(1).uniform(-.3, .3, (32, 2, 128)).astype(np.float32)]

    def line_in(uc, *_):                            # the engine's input bus: what is at the jacks, in place of the converters'
        l, r = struct.unpack("<2I", uc.mem_read(INBUS + 8, 8))
        x = noise[s.blocks & 31]
        uc.mem_write(l, x[:512])
        uc.mem_write(r, x[512:])
        uc.mem_write(INBUS + 16, b"\0\1")
    if fx:
        u.uc.hook_add(UC_HOOK_CODE, line_in, begin=u.sym["insert_process"] & ~1, end=u.sym["insert_process"] & ~1)
    cnt = {"audio": 0, "gui": 0}
    size, poll = {}, [0]

    def blk(uc, a, sz, _):
        g = s.b.stage
        if g not in cnt:
            return
        if g == "gui":                              # (the wait for a DMA2D fill is not counted: test_guiframe.py)
            if a == 0x0807ABC2 and not poll[0]:
                poll[0] = uc.reg_read(UC_ARM_REG_LR) & ~1
            if poll[0]:
                if a != poll[0]:
                    return
                poll[0] = 0
        n = size.get((a, sz))
        if n is None:
            n = size[(a, sz)] = sum(1 for _ in u.md.disasm_lite(bytes(uc.mem_read(a, sz)), a)) or 1
        cnt[g] += n

    def run(n, count=False):
        out, h = [], hashlib.sha256()
        for _ in range(n):
            cnt["audio"] = cnt["gui"] = 0
            assert s.audio_block(), s.b.crashes
            h.update(s.out())
            s.disk_step()
            assert s.gui_frame(), s.b.crashes
            out.append(tuple(cnt.values()))
        return out, h.hexdigest()[:16]

    def notes(on):
        for p in range(8):
            s.pad_msg(0x42 if on else 0x43, p >> 2, p & 3, 60, 100 if on else 0)

    use = lambda *v: [(s.call(u.sym["pf_ensure"] | 1, u.cell(p), IDS[k]), s.setting(u.cell(p), IDS[k], v_)) for p in ALL for k, v_ in v]
    u.screen(2)
    u.steps(12)
    while s.blocks < 320:                           # (a project that holds some takes four blocks more to come in)
        assert s.audio_block(), s.b.crashes
    u.show(0)
    if state == "Main+ opened" and new:             # a tap on the tab of the page that is up
        s.call(u.sym["p2_click"] | 1, u.r32(0x24002E6C) + 0x732D8, TAB0)
        u.steps(3)
        assert u.r32(u.j3() + J3_PF) == 2, hex(u.r32(u.j3() + J3_PF))
    else:
        u.steps(3)
    u.screen(2)
    for v in (((FILT, 1), (SYNC, 0), (FB, 0), (SEND, 500)), ((FILT, 0), (SEND, 0))):
        if state == "used, then put back":
            use(*v)
        u.steps(16)
        notes(1)
        u.steps(12)
        notes(0)
        u.steps(20)
    if state == "used, then put back":
        use((SYNC, DEF[SYNC]), (FB, DEF[FB]))
    for _ in range(250):                            # the last note's release
        assert s.audio_block(), s.b.crashes
    u.steps(56)
    hook = u.uc.hook_add(UC_HOOK_BLOCK, blk)
    u.uc.ctl_flush_tb()
    idle, h0 = run(32)
    notes(1)
    held, h1 = run(32)
    notes(0)
    audio = ([a for a, _ in idle], [a for a, _ in held])
    screens = {"pads": [g for _, g in idle]}
    for name, n in list(SCREENS.items())[1:]:
        u.screen(n, 16)
        screens[name] = [g for _, g in run(32)[0]]
    u.uc.hook_del(hook)
    return dict(audio=audio, sound=(h0, h1), screens=screens, bad=(s.b.crashes, s.b.wild[:3]), entries=[u.count(p) for p in ALL],
                ours=sum(len(u.ours(p)) for p in ALL))


def apart(jobs, wide=4):
    """each life from its own boot, in a process of its own"""
    got, left = {}, list(jobs)
    while left:
        now, left, run = left[:wide], left[wide:], []
        for job in now:
            r, w = os.pipe()
            pid = os.fork()
            if not pid:
                with os.fdopen(w, "wb") as o:
                    o.write(pickle.dumps(life(*job)))
                os._exit(0)
            os.close(w)
            run.append((job, pid, r))
        for job, pid, r in run:
            with os.fdopen(r, "rb") as f:
                got[job] = pickle.loads(f.read())
            os.waitpid(pid, 0)
    return got


STATES = ("never touched", "Main+ opened", "held", "at their defaults", "used, then put back")
CONFIG = ("sixteen pads", "with Inserts and live Inputs")
if sys.argv[1:] == ["pin"]:
    got = apart([(STATES[0], c) for c in (0, 1)])
    for c in (0, 1):
        g = got[STATES[0], c]
        print(f"    {c}: ({g['audio']},\n        { {k: (sum(v), max(v)) for k, v in g['screens'].items()} }),", g["bad"], g["entries"], "SOUND:", g["sound"])
    sys.exit()
got = apart([(s, 0) for s in (*SLOTS, *BOTH)] + [(s, c) for c in (0, 1) for s in STATES if not c or s in ("never touched", "held", "used, then put back")])
check("no crash, no wild read", not any(any(g["bad"]) for g in got.values()), {k: g["bad"] for k, g in got.items() if any(g["bad"])})
for c in (0, 1):
    none = got[STATES[0], c]
    for s in (s for s in STATES if (s, c) in got):
        g, (audio, screens) = got[s, c], WAS[c]
        name = f"{CONFIG[c]}, {s}"
        more = [max(a - b for a, b in zip(x, y)) for x, y in zip(g["audio"], audio)]
        print(f"   {name}: audio, 32 blocks: " + ", ".join(f"{what} {sum(a)} (2.8: {sum(b)})" for what, a, b in zip(("idle", "notes"), g["audio"], audio)) +
              "; frames: " + ", ".join(f"{k} {sum(v) / 32:.0f} ({screens[k][0] / 32:.0f})" for k, v in g["screens"].items()))
        check(f"{name}: no block of the audio task has one instruction more than 2.8's, idle or with a chord", max(more) <= 0, more)
        check("...and not a frame of the screens, 32 together nor the highest",
              all(sum(v) <= screens[k][0] and max(v) <= screens[k][1] for k, v in g["screens"].items()), {k: (sum(v), max(v), screens[k]) for k, v in g["screens"].items()})
        check("...its sound is 2.8's, byte for byte", g["sound"] == SOUND[c], (g["sound"], SOUND[c]))
        check("...the pads' lists as if they had never been there" if s != "held" else "...the values are still there",
              g["entries"] == none["entries"] and not g["ours"] if s != "held" else g["ours"] == 16 * 7, (g["entries"], g["ours"]))
for s, (_, _, mean, most, over) in SLOTS.items():
    g, (audio, screens) = got[s, 0], WAS[0]
    a, b = (sum(sum(x) for x in v) / 64 for v in (g["audio"], audio))
    more = max(max(x - y for x, y in zip(v, w)) for v, w in zip(g["audio"], audio))
    print(f"   {s}, all off: audio, a block {a:.0f} (2.8: {b:.0f}), the most over it {more}; frames: " +
          ", ".join(f"{k} {sum(v) / 32:.0f} ({screens[k][0] / 32:.0f})" for k, v in g["screens"].items()))
    check(f"{s} on what switches nothing on, all off: {mean} instructions a block over 2.8's at most, {most} in one", a - b <= mean and more <= most,
          (a - b, more))
    at = lambda k: over.get(k, (0, 0))
    check(f"...the screens' frames not over 2.8's{f' (but {over})' if over else ''}",
          all(sum(v) <= screens[k][0] + 32 * at(k)[0] and max(v) <= screens[k][1] + at(k)[1] for k, v in g["screens"].items()),
          {k: (sum(v), max(v), screens[k]) for k, v in g["screens"].items()})
    check("...its sound is 2.8's, byte for byte", g["sound"] == SOUND[0], g["sound"])
a, b = ([sum(v, []) for v in [got[s, 0]["audio"]]][0] for s in BOTH)
mean, most = (sum(b) - sum(a)) / 64, max(y - x for x, y in zip(a, b))
print(f"   LFO 2 on Level of each pad: audio, a block {sum(a) / 64:.0f}, on Cutoff too, all off, {mean:+.0f}, the most {most:+d}")
check("LFO 2 on Cutoff of pads that have it on Level: 9 instructions a block more at most, all off, on average, 339 in one", mean <= 9 and most <= 339, (mean, most))
check("...the sound the same, byte for byte", len({got[s, 0]["sound"] for s in BOTH}) == 1 and got[list(BOTH)[0], 0]["sound"] != SOUND[0], [got[s, 0]["sound"] for s in BOTH])
# ---- a note's seven settings (wt_voice.c get_note, get): one shorter walk, stock's own answers
u = Unit()
# ---- what a store that gets one of the nine says to the screen's task asleep (padfx.c pf_touch, pf_stirs): its head is no pad's
for name in ("pf_ensure", "pf_touch"):
    st = u.cell(3)
    u.s.call(u.sym["pf_ensure"] | 1, st, IDS[CUT])
    head = u.r32(st + 4) + 2
    u.w16(head, 0x7A73)
    u.s.call(u.sym[name] | 1, st, IDS[CUT])
    check(f"{name}: a pad's store that slept wakes the screen's task by itself", u.r16(head) == 0, hex(u.r16(head)))
r, bad = np.random.default_rng(5), []
SEVEN = [0x163, 0x164, 0x165, 0x192, 0x193, 0x8B, 0xEA]
near = [i + 32 * k for i in SEVEN for k in range(-4, 5) if 0 < i + 32 * k < 0x400]
at, st = 0x24050000, SCRATCH + 0xF00
for n in [0, 1, 2, 9, *r.integers(3, 140, 60)]:
    ids = [int(i) for i in r.permutation(near + [int(i) for i in r.integers(1, 0x400, 200)])[:n]]
    vals = [int(v) for v in r.integers(-2**31, 2**31, len(ids))]
    u.uc.mem_write(at, b"".join(struct.pack("<HHi", i, int(r.integers(0, 65536)), v) for i, v in zip(ids, vals)) + struct.pack("<HHi", 0x8B, 0, 77))
    u.uc.mem_write(st, struct.pack("<IIBBHH", 0, at if n != 9 else 0, 3, 0, len(ids), 200))
    first = lambda i: vals[ids.index(i)] & 0xFFFFFFFF if i in ids and n != 9 else 0
    s7 = SCRATCH + 0xE80
    u.s.call(u.sym["get_note"] | 1, st, s7, on="audio")
    got = list(struct.unpack("<7I", u.uc.mem_read(s7, 28)))
    one = [u.s.call(u.sym["get"] | 1, st, i, on="audio")[1] & 0xFFFFFFFF for i in SEVEN + ids[-1:]]
    if got != [first(i) for i in SEVEN] or one != [first(i) for i in SEVEN + ids[-1:]]:
        bad.append((n, got, one))
check("a note's settings from its pad's list: the first entry of each, 0 for one that is not there, on 64 lists", not bad, bad[:2])
done()
