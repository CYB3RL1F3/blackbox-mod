"""The rig of test_saveload.py, test_slorder.py and test_grpfile.py (.clip and .seq files; 2.10: the groups): the firmware booted (fwrig.py), an exFAT
card behind its own FatFs (cardrig.py), and stand-ins, compiled here, in the place of clipfile.c's and seqfile.c's functions
(saveload.h): cf_write / sf_write print CTL.cells <cell>s with fragxml.c, cf_read / sf_read read them with stock's reader,
cf_begin .. answer what CTL says; every call is counted. clipgrp.c's and seqgrp.c's (2.10) are answered the same way from a second
such block, CTL2: setc(group=1, ...), getc(..., group=1). slu_frame is left out (it would take the results)."""
import os
import re
import struct
import subprocess
import sys
import time

from unicorn import UC_HOOK_CODE, UC_PROT_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP)

import cardrig
import fwrig

T0, FAILS = time.time(), []
STAMP = lambda: f"  ({time.time() - T0:.0f} s)" if os.environ.get("SL_TIME") else ""  # noqa: E731
DISK, APP, J3_WT = fwrig.DISK_OBJ, fwrig.APP, 0x40
CMD = 0x1A
OK, WAIT, BUSY, ROOM, CARD, FULL, BAD, WAV, ZONES, EXISTS, SOME = range(11)
CLIP, SEQ, CLIPS, SEQS = range(4)
SAVE, LOAD = 0, 1
SL_BYTES = int(re.search(r"#define SL_BYTES (0x[0-9a-f]+)u", open("src/files/saveload.h").read()).group(1), 16)
BLOB, CTL, CTL2, SCR = 0x72000000, 0x72008000, 0x72008400, 0x72009000
G_END = 0x7200FF00                       # (not emu.py's RET: a block translated without an end there would not end later)

STANDIN = r"""
#include <stdint.h>
#include "files/saveload.h"
struct ctl {
    int snap_ret[2], read_ret[2], begin_ret[2], frame_ret[2], cancel_ret[2];
    unsigned snaps[2], writes[2], reads[2], begins[2], frames[2], cancels[2], id[2], on[2];
    unsigned cells, longval, read_cells, read_sum, active[2];
    char path[256];
};
#define C0 ((volatile struct ctl *)CTL)
#define C ((volatile struct ctl *)(CTL + (kind >> 1) * 0x400))    /* a group's: CTL2 */
#define k (kind & 1)
#define fx_open ((void (*)(void *, const char *))(A_fx_open | 1))
#define fx_close ((void (*)(void *))(A_fx_close | 1))
#define fx_int ((void (*)(void *, const char *, int32_t))(A_fx_int | 1))
#define fx_str ((void (*)(void *, const char *, const char *))(A_fx_str | 1))
#define fx_params ((void (*)(void *, uint8_t *))(A_fx_params | 1))
#define fx_mods ((void (*)(void *, uint8_t *))(A_fx_mods | 1))
#define fx_sequence ((void (*)(void *, uint8_t *, int, int, int, int))(A_fx_sequence | 1))
#define FN(a) ((a) | 1u)
#define P(x) ((char *)0x72008800 + (x))
static int snap(int kind, unsigned id) { C->snaps[k]++; C->id[k] = id; return C->snap_ret[k]; }
static void put(void *prn, int kind)
{
    C->writes[k]++;
    for (unsigned i = 0; i < C0->cells; i++) {
        fx_open(prn, "cell");
        fx_int(prn, "row", (int)(i * 7919u) - 5);
        fx_int(prn, "column", (int)i);
        fx_str(prn, "filename", "Presets\\Boot\\kick <&> \"1\".wav");
        fx_open(prn, "params");
        for (unsigned j = 0; j < 8; j++) {
            char name[8] = {'g', 'a', 'i', 'n', 'd', 'b', (char)('0' + j), 0};
            fx_int(prn, name, (int)(i * j));
        }
        fx_close(prn);
        fx_close(prn);
    }
    if (C0->longval) {
        char *v = (char *)0x7200a000;
        for (unsigned i = 0; i < C0->longval; i++)
            v[i] = i % 449 == 448 ? '\'' : (char)('A' + i % 26);
        v[C0->longval] = 0;
        fx_open(prn, "modsource");
        fx_str(prn, "src", v);
        fx_close(prn);
    }
}
static int get(const char *path, int kind)
{
    uint32_t doc[0x16c / 4 + 1];
    unsigned n = 0, sum = 0, i;
    C->reads[k]++;
    for (i = 0; path[i]; i++)
        C->path[i] = path[i];
    C->path[i] = 0;
    ((void (*)(void *, int, int))FN(0x0804ac6c))(doc, 1, 0);
    int ok = ((int (*)(const char *, void *, uint32_t, void *))FN(0x080971cc))(path, *(void **)(0x2401f508 + 0x2b0),
                                                                              *(uint32_t *)(0x2401f508 + 0x2b4), doc);
    if (ok) {
        void *(*child)(void *, const char *) = (void *)FN(0x08049ea4), *(*next)(void *, const char *) = (void *)FN(0x08049f10);
        void *(*attr)(void *, const char *) = (void *)FN(0x0804a4c4);
        int (*num)(void *, int *) = (void *)FN(0x0804a03c);
        void *e = child(doc, "document");
        e = e ? child(e, "session") : 0;
        ok = e != 0;
        for (e = e ? child(e, "cell") : 0; e; e = next(e, "cell")) {
            int v = 0;
            void *a = attr(e, "row");
            if (a)
                num(a, &v);
            n++;
            sum = sum * 31u + (unsigned)v;
        }
    }
    ((void (*)(void *))FN(0x080499d0))(doc);
    C->read_cells = n;
    C->read_sum = sum;
    return ok ? C->read_ret[k] : SL_E_BAD;
}
static int begin(int kind, unsigned id)
{
    C->begins[k]++;
    C->on[k] = id;
    C->active[k] = C->begin_ret[k] == SL_WAIT;
    return C->begin_ret[k];
}
static int frame(int kind)
{
    C->frames[k]++;
    if (!C->active[k])
        return SL_E_BUSY;                 /* cancelled */
    if (C->frame_ret[k] != SL_WAIT)
        C->active[k] = 0;
    return C->frame_ret[k];
}
static int cancel(int kind)
{
    C->cancels[k]++;
    if (C->cancel_ret[k] > 0) {           /* a few passes before it lets go */
        C->cancel_ret[k]--;
        return 1;
    }
    C->active[k] = 0;
    return 0;
}
int x_cf_snap(unsigned id) { return snap(0, id); }
int x_sf_snap(unsigned id) { return snap(1, id); }
void x_cf_write(void *p) { put(p, 0); }
void x_sf_write(void *p) { put(p, 1); }
static int missing(int v, struct sl_res *r)
{
    if (v == SL_E_WAV || v == SL_SOME) {
        const char *w = "Presets\\Boot\\gone.wav";
        unsigned i = 0;
        for (; w[i]; i++)
            r->name[i] = w[i];
        r->name[i] = 0;
        r->more = 3;
    }
    return v;
}
int x_cf_read(const char *p, struct sl_res *r) { return missing(get(p, 0), r); }
int x_sf_read(const char *p, struct sl_res *r) { (void)r; return get(p, 1); }
int x_cf_begin(unsigned id) { return begin(0, id); }
int x_sf_begin(unsigned id) { return begin(1, id); }
int x_cf_frame(void) { return frame(0); }
int x_sf_frame(void) { return frame(1); }
int x_cf_cancel(void) { return cancel(0); }
int x_sf_cancel(void) { return cancel(1); }
int x_cf_waiting(unsigned id) { return C0->active[0] && C0->on[0] == id; }
int x_sf_waiting(unsigned id) { return C0->active[1] && C0->on[1] == id; }
int x_cg_snap(unsigned id) { return snap(2, id); }
int x_sg_snap(unsigned id) { return snap(3, id); }
void x_cg_write(void *p) { put(p, 2); }
void x_sg_write(void *p) { put(p, 3); }
int x_cg_read(const char *p, struct sl_res *r, uint16_t *pass) { return (*pass)++ ? missing(get(p, 2), r) : SL_WAIT; }
int x_sg_read(const char *p, struct sl_res *r, uint16_t *pass) { (void)r; return (*pass)++ ? get(p, 3) : SL_WAIT; }
int x_cg_begin(unsigned id) { return begin(2, id); }
int x_sg_begin(unsigned id) { return begin(3, id); }
int x_cg_frame(void) { return frame(2); }
int x_sg_frame(void) { return frame(3); }
int x_cg_cancel(void) { return cancel(2); }
int x_sg_cancel(void) { return cancel(3); }
#define C2 ((volatile struct ctl *)(CTL + 0x400))
int x_cg_waiting(unsigned id) { return C2->active[0] && id < 0x100; }
int x_sg_waiting(unsigned id) { return C2->active[1] && id >= 0x100; }
int x_sg_open(void) { return C2->longval ? (int)C2->longval : SL_OK; }
/* the same text through stock's printer on an open FIL, as savexml.c prints a project */
void x_ref(void *fil, unsigned kind)
{
    uint32_t p[0x2f4 / 4 + 8];
    for (unsigned i = 0; i < 8; i++)
        p[0x2f4 / 4 + i] = 0;
    ((void (*)(void *, void *, int, int))FN(0x0804b148))(p, fil, 0, 0);
    ((uint8_t *)p)[0x4c] = 1;
    void (*print)(void *, const char *, ...) = (void *)FN(0x0804b1c4);
    print(p, (const char *)0x080cf3e8, (const char *)0x080cffac);
    ((uint8_t *)p)[0x3c] = 0;
    print(p, (const char *)0x080cb084, (const char *)0x080cafd8);
    fx_open(p, "document");
    fx_open(p, "session");
    fx_int(p, "version", 2);
    put(p, (int)kind);
    fx_close(p);
    fx_close(p);
}
/* a pad's <cell> as a .clip has it */
void x_pad(void *prn)
{
    uint8_t *cell = *(uint8_t **)0x72008ff0;
    fx_open(prn, "cell");
    fx_params(prn, cell);
    fx_mods(prn, cell);
    fx_close(prn);
    cell = *(uint8_t **)0x72008ff4;       /* ... and a pattern layer as a .seq has it */
    if (cell) {
        fx_open(prn, "cell");
        fx_sequence(prn, cell, 0, 0, 1, 0);
        fx_close(prn);
    }
}
"""
NAMES = [f"{p}_{n}" for p in ("cf", "sf", "cg", "sg") for n in ("snap", "write", "read", "begin", "frame", "cancel", "waiting")]
NAMES += ["sg_open"]
F = {n: 4 * i for i, n in enumerate(
    "snap_ret.0 snap_ret.1 read_ret.0 read_ret.1 begin_ret.0 begin_ret.1 frame_ret.0 frame_ret.1 cancel_ret.0 cancel_ret.1 "
    "snaps.0 snaps.1 writes.0 writes.1 reads.0 reads.1 begins.0 begins.1 frames.0 frames.1 cancels.0 cancels.1 id.0 id.1 on.0 on.1 "
    "cells longval read_cells read_sum active.0 active.1".split())}


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]") + STAMP(), flush=True)
    if not ok:
        FAILS.append(name)


def standins(sym):
    os.makedirs("out/sl", exist_ok=True)
    open("out/sl/standin.c", "w").write(STANDIN)
    defs = [f"-DA_{n}={sym[n] & ~1:#x}" for n in ("fx_open", "fx_close", "fx_int", "fx_str", "fx_params", "fx_mods", "fx_sequence")]
    subprocess.run(["arm-none-eabi-gcc", "-mcpu=cortex-m7", "-mthumb", "-mfloat-abi=hard", "-mfpu=fpv5-d16", "-Os", "-w",
                    "-ffreestanding", "-nostdlib", "-fno-builtin", "-Isrc", f"-DCTL={CTL:#x}", f"-Wl,-Ttext={BLOB:#x}",
                    "-Wl,-e,0", *defs, "-o", "out/sl/standin.elf", "out/sl/standin.c"], check=True)
    subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", "out/sl/standin.elf", "out/sl/standin.bin"], check=True)
    nm = subprocess.run(["arm-none-eabi-nm", "out/sl/standin.elf"], capture_output=True, text=True, check=True).stdout
    return open("out/sl/standin.bin", "rb").read(), {p[2]: int(p[0], 16) & ~1 for p in map(str.split, nm.splitlines())}


# ------------------------------------------------------------------------------------------------ the boot
s = fwrig.Sim(fwrig.IMAGE)
assert s.ok, s.b.crashes
e, uc, S = s.e, s.uc, s.e.sym
w32 = lambda a: e.r32(a) & 0xFFFFFFFF  # noqa: E731
if "sl_cmd" not in S or "fx_params" not in S:
    print("FAIL this build has no .clip / .seq files (sl_cmd)")
    sys.exit(1)
s.settle(5)
ok_, one_, BOOTED = s.save_project()
assert ok_ and one_
uc.mem_map(BLOB, 0x10000)
blob, X = standins(S)
uc.mem_write(BLOB, blob)
for n in NAMES:
    e.stubs[S[n]] = lambda a=X["x_" + n]: uc.reg_write(UC_ARM_REG_PC, a | 1)
e.stub(S["slu_frame"])


def setc(group=0, **kw):
    for k, v in kw.items():
        for i, x in enumerate(v if isinstance(v, (tuple, list)) else [v]):
            e.w32((CTL2 if group else CTL) + F[k if k in F else f"{k}.{i}"] , x)


def getc(name, k=None, group=0):
    return e.r32((CTL2 if group else CTL) + F[name if k is None else f"{name}.{k}"])


def fresh():
    uc.mem_write(CTL, bytes(0x300))
    uc.mem_write(CTL2, bytes(0x300))
    setc(cells=20, longval=0)


def text(a, p):
    uc.mem_write(a, p.encode("latin1") + b"\0")
    return a


def gui(fn, *a):
    ok, r = s.call(S[fn], *a, on="gui")
    assert ok, s.b.crashes
    return r - (1 << 32) if r >> 31 else r


ASK, KEEP, REPLACE = 0, 1, 2


def save(kind=CLIP, id_=0x12, folder="\\Clips", stem="Bass", how=KEEP):
    return gui("sl_save", kind, id_, text(SCR, folder), text(SCR + 0x200, stem), how)


def load(kind=CLIP, id_=0x12, path="\\Clips\\Bass.clip"):
    return gui("sl_load", kind, id_, text(SCR, path))


def result():
    if not gui("sl_result", SCR + 0x400):
        return None
    kind, op, status, _, id_, more = struct.unpack("<BBBBHH", uc.mem_read(SCR + 0x400, 8))
    return dict(kind=kind, op=op, status=status, id=id_, more=more,
                name=bytes(uc.mem_read(SCR + 0x408, 256)).split(b"\0")[0].decode("latin1"))


def disk():
    assert s.disk_step(), s.b.crashes


def frame():
    assert s.gui_frame(), s.b.crashes


def finish(limit=60, frames=True):
    """disk passes and GUI frames until the request has ended -> its result"""
    for n in range(limit):
        disk()
        if frames:
            frame()
        r = result()
        if r:
            return r
    raise AssertionError("the request did not end")


UNDO1, UNDO2 = "\\Clips\\.undo1.clipgrp", "\\Clips\\.undo2.clipgrp"     # saveload.c undo_file


def undo_files():
    """2.11, the pads a .clip / .clipgrp load is about to replace, written in a pass of the disk task of its own after the read
    (saveload.c keep_old): name -> text, of those on the card"""
    t = ON_IT[0].tree()
    return {k: t[k] for k in (UNDO1, UNDO2) if k in t}


def holds(t, pads):
    """an UNDO file's text is whole and has the live <cell> of these pads (bit row * 4 + col), of no others"""
    return bool(t) and t.startswith(b"\xef\xbb\xbf<?xml") and t.endswith(b"</document>\n") and re.findall(
        rb'<cell row="(\d)" column="(\d)" layer="0"', t) == [(b"%d" % (q >> 2), b"%d" % (q & 3)) for q in range(16) if pads >> q & 1]


def state():
    """the SL_BYTES block's address, 0 = not taken"""
    ok, r = s.call(S["sl_state"], 0, on="gui")
    assert ok
    return r


def heap():
    return w32(fwrig.TOP), w32(fwrig.LOW)


def ring():
    return w32(DISK + 0x120), w32(DISK + 0x124)


ON_IT = [None]                          # the card in the slot (cardrig.RealCard)


def new_card(files=None, clusters=512, spc=8):
    ON_IT[0] = cardrig.RealCard(s, files, clusters, spc)
    return ON_IT[0]


def size_of():
    nm = subprocess.run(["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True, text=True, check=True).stdout
    return {p[3]: (int(p[0], 16) & ~1, int(p[1], 16)) for p in map(str.split, nm.splitlines()) if len(p) == 4}


SPAN = size_of()


def snapshot():
    """the unit's memory, tasks and card, for restore"""
    mem = [(a, bytes(uc.mem_read(a, b - a + 1))) for a, b, p in uc.mem_regions()
           if p & UC_PROT_WRITE and not 0x08000000 <= a < 0x08200000]
    return mem, {k: dict(v) for k, v in s.tasks.items()}, bytes(ON_IT[0].img.d), uc.context_save()


def restore(st):
    for a, d in st[0]:
        uc.mem_write(a, d)
    s.tasks = {k: dict(v) for k, v in st[1].items()}
    ON_IT[0].img.d[:] = st[2]
    uc.context_restore(st[3])


class Stops:
    """stop `task` at every instruction of the ranges [(address, bytes)] it comes to, and where the stubs `at` are: `there`
    runs, then the task goes on. (One hook a range, taken away again: the emulator looks through them all for every
    instruction it translates)"""

    def __init__(self, ranges, at=()):
        self.on, self.was = None, {a: e.stubs.get(a) for a in at}
        for a, old in self.was.items():
            e.stubs[a] = lambda a=a, old=old: self.hit(a, old)
        self.hooks = [uc.hook_add(UC_HOOK_CODE, lambda _u, a, _s, _d: self.hit(a), begin=lo, end=lo + n - 1) for lo, n in ranges]

    def off(self):
        for h in self.hooks:
            uc.hook_del(h)
        for a, old in self.was.items():
            if old:
                e.stubs[a] = old
            else:
                e.stubs.pop(a, None)

    def hit(self, a, old=None):
        if self.on and s.running == self.on:
            if s.skip_yield:
                s.skip_yield = False
            else:
                self.at = a
                s.yielded = True
                uc.emu_stop()
                return
        if old:
            old()

    def step(self, task, there):
        """one pass of `task`'s loop -> how many stops"""
        self.on, n = task, 0
        r = s._resume(task, 400_000_000)
        while r == "yield":
            on, self.on = self.on, None
            there(self.at)
            n += 1
            self.on = on
            r = s._resume(task, 400_000_000)
        self.on = None
        assert r == "done", s.b.crashes
        return n


def as_task(fn, *args):
    """fn(args) below the GUI's own frame, as the task "g": Stops.step("g", ..) runs it to its end; g_result() after it"""
    uc.context_restore(s.tasks["gui"]["ctx"])
    for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(reg, v)
    uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
    uc.reg_write(UC_ARM_REG_LR, G_END | 1)
    e.stubs[G_END] = lambda: s._loophead(G_END)
    s.tasks["g"] = dict(ctx=uc.context_save(), pc=S[fn] & ~1, loop=G_END)


def g_result():
    uc.context_restore(s.tasks["g"]["ctx"])
    r = uc.reg_read(UC_ARM_REG_R0)
    return r - (1 << 32) if r >> 31 else r


def blocks():
    """the heap's blocks from its own list: [(header, bytes)], highest first; None: the list is broken"""
    out, h, low = [], w32(0x24002E7C), w32(fwrig.TOP)
    last = 0xC4000000
    while h:
        if not 0xC0000000 <= h < 0xC4000000 or len(out) > 4000:
            return None
        prev, nxt, size, tag = struct.unpack("<4I", uc.mem_read(h, 16))
        if tag != h + 16 or h + size > last or h < low:
            return None
        out.append((h, size))
        last, h = h, nxt
    return out


def request_project(name=b"Boot"):
    uc.mem_write(fwrig.SCRATCH + 0x400, name + b"\0")
    ok, _ = s.call(0x08090B78, DISK, fwrig.SCRATCH + 0x400, on="gui")
    assert ok
