"""The rig of the tests of a Granular pad's Insert and Input rows (test_insgran*.py, 2.12). The engine side is a Sample pad's own
(insert.c's hooks stand in the pad process both kinds share: FUN_080596b0, after its loop over the voices, which has a branch for the
granular ones), so what these tests hold a Granular pad to is mostly a Sample pad next to it.
Snd: padfxrig.py's unit (whole firmware, noise at power-on) with the Pad FX running, a line at the input jacks, and each pad's mix
caught as the insert gets it and as it leaves it."""
import json
import os
import struct

import numpy as np

import fwrig  # noqa: E402
import padfxrig  # noqa: E402
from padfxrig import CLR, COPY, PASTE, SET, check, done, fails  # noqa: E402,F401
from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1  # noqa: E402

INS, INP = 0x1B6, 0x1C7
TYPES = ["Off", "Phaser", "Flanger", "Gate", "Transnt"]
SOURCES = ["Off", "In 1", "In 2", "In 1+2"]
SAMPLE, CLIP, SLICER, GRAN = range(4)
IDS = list(range(0x1B6, 0x1BF)) + list(range(0x1C2, 0x1C8)) + list(range(0x170, 0x177))
XML = ["insfx", "insphaser", "insflanger", "insrate", "insdepth", "insmanual", "insfeedback", "insspread", "insmix", "insthresh", "insattack",
       "inshold", "insrelease", "insfloor", "insinput", "instrmodel", "instrattack", "instrsustain", "instrspeed", "instrlength", "instroutput", "instrmix"]
SET_N, ST_N = 76, 8444                               # sizeof struct ins_set, struct ins_state (insert.h)
# every effect, every model, on knobs that are no defaults
WET = [(f"Phaser {n}", dict(insfx=1, insphaser=m, insrate=700, insmix=600, insfeedback=500)) for m, n in enumerate(["Pebble", "Ninety", "Vibe", "Deep", "Steps"])] + \
      [(f"Flanger {n}", dict(insfx=2, insflanger=m, insrate=600, insmix=500, insspread=700)) for m, n in enumerate(["Electra", "Jet", "Tape", "Metal"])] + \
      [("Gate", dict(insfx=3, insthresh=900, insattack=100, insrelease=300))] + \
      [(f"Transnt {n}", dict(insfx=4, instrmodel=m, instrattack=700, instrsustain=-400)) for m, n in enumerate(["Differ", "Punch", "Smooth"])]


def forked(fn, *a, **k):
    """fn in a child of this process, from the state here -> what it returned (json)"""
    r, w = os.pipe()
    p = os.fork()
    if not p:
        try:
            d = ["ok", fn(*a, **k)]
        except BaseException:   # noqa: BLE001
            import traceback
            d = ["died", traceback.format_exc()]
        with os.fdopen(w, "w") as f:
            json.dump(d, f)
        os._exit(0)
    os.close(w)
    with os.fdopen(r) as f:
        d = json.load(f)
    os.waitpid(p, 0)
    assert d[0] == "ok", d[1]
    return d[1]


class Snd(padfxrig.Unit):
    def __init__(self, b2live=True, mono=()):
        super().__init__(b2live)
        for k in mono:
            self.s.card.files[f"g{k}.wav"] = fwrig.wav16(24000 + 6000 * k, ch=1, seed=k + 3)
        if "pfx_tick" in self.sym:
            self.e.stubs.pop(self.sym["pfx_tick"] & ~1, None)      # the pad's own filter and delay run here
        self.bank = self.r32(0x38800F70) + 0x56800 + 0xB000        # insert.c's
        self.line = 0.0                                            # In 1's 440 Hz and In 2's 660 Hz: how loud, or how loud each (a pair)
        run = self.s.b.run

        def with_line(start, until, sp, count, stage, args=()):
            if stage == "audio in" and self.line:                   # the converters' block, before the audio task reads it
                n = self.s.blocks * 128 + np.arange(128)
                x = np.stack([np.sin(2 * np.pi * 440 * n / 48000), np.sin(2 * np.pi * 660 * n / 48000)], 1) * np.asarray(self.line) * 2 ** 31
                self.uc.mem_write(fwrig.AUD_IN, x.astype("<i4").tobytes())
            return run(start, until, sp, count, stage, args)
        self.s.b.run = with_line

    def pads(self, pads):
        """{pad: (mode, settings, WAV)} loaded"""
        self.load(self.project({p: (m, {"polymode": 2, "samtrigtype": 1, **at}, [], w) for p, (m, at, w) in pads.items()}))

    def entry(self, p):
        """what the engine has of the pad's insert: type, model, input"""
        return list(self.uc.mem_read(self.bank + 8 + p * SET_N, 3))

    def ins(self, p):
        """the pad's own insert settings, as saved"""
        s = self.store(p)
        return {n: s[i] for n, i in zip(XML, IDS) if i in s}

    def note(self, p, on=True, n=60):
        self.s.pad_msg(0x42 if on else 0x43, p >> 2, p & 3, n, 100 if on else 0)

    def buf(self, o):
        """stock's buffer: (left, right or None)"""
        cap, ln, l, r = struct.unpack("<4I", self.uc.mem_read(o, 16))
        silent, two = self.uc.mem_read(o + 16, 2)
        a = [np.frombuffer(bytes(self.uc.mem_read(x, 4 * (ln or cap))), np.float32) * (not silent) for x in ([l, r] if two else [l])]
        return a if two else [a[0], None]

    def catch(self):
        """every pad's mix as insert_process gets it and as it leaves it, and the live input's own block: .got[pad] = [(before, after,
        line)]; .order: the pad of each call"""
        self.got, self.order, at = {}, [], {}

        def go(uc, a, sz, _):
            i = self.r32(uc.reg_read(UC_ARM_REG_R0) + 0x18)
            o, b = uc.reg_read(UC_ARM_REG_R1), self.r32(0x2400A9C0 + 0x9A74) + 0x128E0 + 0x1583C
            at.update(p=(i >> 8 & 3) * 4 + (i & 3), o=o, b=self.buf(o), lr=uc.reg_read(UC_ARM_REG_LR) & ~1, line=self.buf(b))
            self.order.append(at["p"])

        def back(uc, a, sz, _):
            if at and a == at["lr"]:
                self.got.setdefault(at["p"], []).append((at["b"], self.buf(at["o"]), at["line"]))
                at.clear()
        f = self.sym["insert_process"] & ~1
        ends = self.sym["insert_run_a"] & ~1, self.sym["insert_run_b"] & ~1
        self.uc.hook_add(UC_HOOK_CODE, go, begin=f, end=f)
        for x in ends:
            self.uc.hook_add(UC_HOOK_CODE, back, begin=x, end=x + 40)
        self.uc.ctl_flush_tb()

    def run(self, n):
        self.steps(n, gui=False)

    def each(self, blocks):
        """run them -> insert_process's instructions a block, by pad (after catch())"""
        self.order.clear()
        self.count_on("insert_process")
        self.run(blocks)
        self.count_off()
        assert len(self.order) == len(self.fn["insert_process"])
        return {p: sum(n for q, n in zip(self.order, self.fn["insert_process"]) if q == p) // blocks for p in set(self.order)}

    def alone(self, p, blocks):
        """the insert of pad p alone (ins_render, bank 2, a state of its own that starts clean) on the blocks given"""
        q = 15
        self.uc.mem_write(self.bank + 8 + q * SET_N, bytes(self.uc.mem_read(self.bank + 8 + p * SET_N, 2)) + b"\0\0"
                          + bytes(self.uc.mem_read(self.bank + 8 + p * SET_N + 4, SET_N - 4)))
        st, l, r, out = self.bank + 8 + 16 * SET_N + q * ST_N, fwrig.AUD_OUT + 0x9000, fwrig.AUD_OUT + 0x9400, []
        self.uc.mem_write(st, bytes(ST_N))
        for a, b in blocks:
            self.uc.mem_write(l, a.tobytes())
            if b is not None:
                self.uc.mem_write(r, b.tobytes())
            assert self.s.call(self.sym["ins_render"] | 1, st, self.bank + 8 + q * SET_N, l, r if b is not None else 0, len(a), on="audio")[0]
            out.append([np.frombuffer(bytes(self.uc.mem_read(x, 4 * len(a))), np.float32) if y is not None else None for x, y in ((l, a), (r, b))])
        return out


def same(a, b):
    """two lists of blocks, bit for bit"""
    return len(a) == len(b) and all((x is None) == (y is None) and (x is None or x.tobytes() == y.tobytes()) for i, j in zip(a, b) for x, y in zip(i, j))


def loud(blocks):
    return float(np.sqrt(np.mean([(x ** 2).mean() for b in blocks for x in b if x is not None]))) if blocks else 0.0
