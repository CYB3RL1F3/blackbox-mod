"""A pad's own filter and delay in the whole firmware, the rest of test_paddelay4.py's.

Checked:
 - VEL on Cutoff, on Send from 0, on Filter from Off, on every kind of pad: a note's first block has its own value, not the note
   before's nor none;
 - a pad's CLEAR while eight pads ring: its repeats go, the others' stay; a project picked: all go before its file is read, the
   chunks are back, nothing of it comes back; the loaded project's own delays run."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from pdrig import *


class Vel(Unit):
    def project(self, x, sends, own, sets):
        x = Unit.project(self, x, sends, own, sets)
        for q, dest in ((2, "pfcutoff"), (3, "pfcutoff"), (4, "pfcutoff"), (7, "pfcutoff"), (0, "pdsend"), (1, "pdsend"), (6, "pdsend"), (5, "pfilter")):
            m = re.search(rf'<cell row="{q // 4}" column="{q % 4}" layer="0" .*?<slices', x, re.S)
            x = x.replace(m.group(0), m.group(0)[:-7] + f'<modsource dest="{dest}" src="velocity" slot="0" amount="1000"/>\n            <slices')
        return x


def velocity(only=tuple(range(8))):
    """stock's VEL is (velocity - 100) / 100"""
    ON_WHAT = {0: "send", 1: "send", 2: "cut", 3: "cut", 4: "cut", 5: "filt", 6: "send", 7: "cut"}
    R, out = Vel(own={q: dict(filt=ON, cut=.5) if k == "cut" else dict(sync=1, fb=0.0) if k == "send" else dict(cut=.3) for q, k in ON_WHAT.items()}), []
    ran = []
    R.hook(R.e.sym["pfx_run"], lambda u, a, sz, _: ran.append((R.reg(UC_ARM_REG_R0) - R.INS - 8) // O["ins_set"]))

    def hit(q, k, vel):
        """a note: in the first block that has sound of it, did the pad's stage run, with what value; chunks held after it"""
        heard = []
        h = [R.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: heard.append(pad_of(R, R.reg(UC_ARM_REG_R4))) if R.obj(R.reg(UC_ARM_REG_R1)).any() else None, begin=a, end=a) for a in SENDS["bus"]]
        R.uc.ctl_flush_tb()
        if q > 5:
            R.play()                                                            # (a clip starts with the bar)
        R.s.pad_msg(0x42, q // 4, q % 4, 38 if q in (4, 5) else 60, vel)
        for b in range(400):
            heard.clear()
            ran.clear()
            R.block(gui=False)
            if q in heard:
                break
        for x in h:
            R.uc.hook_del(x)
        R.uc.ctl_flush_tb()
        v = np.frombuffer(bytes(R.uc.mem_read(R.PF + O["val"] + q * O["pad"], 32)), np.float32)[NAMES.index(k)]
        r = q in heard and q in ran, float(v), R.line(q)[0]
        for _ in range(6):
            R.block()
        R.hush()
        for _ in range(4):
            R.block()
        R.uc.mem_write(R.PF + O["drop"], b"\xff\0")
        for _ in range(4):
            R.block()
        return r
    R.play()
    for q, k in sorted(ON_WHAT.items(), key=lambda x: only.index(x[0]) if x[0] in only else 99)[:len(only)]:
        base, r = .5 if k == "cut" else 0.0, [hit(q, k, v) for v in (64, 127, 64)]
        w = [min(1.0, max(0.0, base + v)) if k != "filt" else float(int(max(0.0, 2 * v) + .5)) for v in (-.36, .27, -.36)]
        ok = all(x[0] and abs(x[1] - y) < .002 for x, y in zip(r, w)) and (k != "send" or [x[2] > 0 for x in r] == [False, True, False])
        out.append((f"{KINDS[q]}, VEL on {dict(cut='Cutoff', send='Send at 0', filt='Filter Off')[k]}: a soft, a loud, a soft note, each its own from its first block", bool(ok),
                    f"{[(x[0], round(x[1], 3), x[2]) for x in r]}, wanted {np.round(w, 3).tolist()}"))
    out.append(("no crash", not R.s.b.crashes, ""))
    return out


def leave():
    own = {q: dict(send=1.0, sync=2, fb=1.0, filt=q % 3, cut=.7, ping=q & 1) for q in range(8)}
    R, out = Unit(sends=(0, 0, 0, 0), own=own), []
    R.s.call(0x0809EAEC, fwrig.APP, 2, 0, 0)                                      # the pads' screen
    loud = lambda n: max(float(np.abs(((np.frombuffer(R.s.out(), np.int32).astype(np.int64) + (1 << 23)) % (1 << 24) - (1 << 23))[:512]).max()) / 2 ** 23 for _ in range(n) if R.block(gui=True) is None)
    QUEUE = 0x24000DE0                                                          # the app's own messages, as a screen posts them

    def msg(mid, q):
        n = R.e.r32(QUEUE + 0x604)
        R.uc.mem_write(QUEUE + (n & 63) * 24, struct.pack("<HHIHHIII", mid, 0, 0x080CFBA4, (q >> 2) << 4 | q & 3, 0, 0, 0, 0))
        R.uc.mem_write(QUEUE + 0x604, struct.pack("<I", n + 1))
        R.block(gui=True)

    def empty():
        """the Projects screen's pick, first half: the app empties its cells (FUN_0809e0d0), in the GUI task's own frame"""
        def take():
            if R.e.r16(R.reg(UC_ARM_REG_R1)) == 0x7E00:
                R.uc.reg_write(UC_ARM_REG_PC, 0x0809E0D1)
        R.e.stubs[0x080A1718] = take
        R.uc.ctl_flush_tb()
        msg(0x7E00, 0)
        del R.e.stubs[0x080A1718]
        R.uc.ctl_flush_tb()

    def ring():
        R.play()
        for q in range(8):
            R.on(q)
        for _ in range(60):
            R.block(gui=True)
        R.hush()
        for _ in range(60):
            R.block(gui=True)
    chunks = lambda: [R.line(q)[0] for q in range(8)]
    ring()
    held = chunks()
    a = loud(4)
    msg(0x25, 3)                                                                # CLEAR
    msg(0x25, 4)
    for _ in range(3):
        R.block(gui=True)
    now = chunks()
    out.append(("CLEAR on two pads that ring: their repeats go, the others' stay", min(held) > 0 and now[3] == now[4] == 0 and all(now[q] for q in (0, 1, 2, 5, 6, 7)), f"{held} -> {now}"))
    empty()
    for _ in range(3):
        R.block(gui=True)
    now = chunks()
    c = loud(4)
    out.append(("a project picked while they ring: all of it goes, before the file is read", not any(now) and a > .01 and c < 2e-4 and R.pd("nfree") == CHUNKS, f"{now}, level {a:.3f} -> {c:.6f}"))
    assert R.s.request_load(R.x.encode())[0]
    for _ in range(110):
        assert R.s.step(gui=True), R.s.b.crashes
    b = loud(8)
    out.append(("   and nothing of it comes back", b < 2e-4 and not any(chunks()), f"{b:.6f}"))
    ring()
    c = chunks()
    out.append(("   the loaded project's own delays run", min(c) > 0, c))
    out.append(("no crash", not R.s.b.crashes, ""))
    return out


if __name__ == "__main__":
    cases(dict(velocity=velocity, leave=leave))
