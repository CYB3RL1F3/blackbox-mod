"""PGM Out (2.12, pgm.c): what leaves the unit, where and when. The rows and the project they are saved in: test_pgm.py.

Real: the whole firmware (fwrig.py), each place MIDI leaves by read as what is plugged there would (pgmrig.py).
  where     USB Dev Out off: the two jacks; on: the USB-A jack and the computer too; two bytes, once, whatever MIDI Out says
  when      a turn: the value it rests on, once, 200 ms after the last step, however many steps; one step away and back sends it
            again; a project with another value: at once; with the same one, with Off, a channel under Off: nothing
  whole     the audio task stopped in at every instruction of it that leaves interrupts on, with notes of its own to send: every stream
            is whole messages, each once; and nothing of stock's MIDI object is written with interrupts on
  cost      an audio block runs the same instructions and gives the same bytes with and without it; a GUI frame of a project without
            the two never gets to it, a settled one runs under 70 instructions of it"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib

from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

import fwrig
from pgmrig import (ENGINE, MIDI, MIDI_END, P_MIDIOUT, P_PGM, P_PGMCH, P_USBOUT, SCRATCH, SEND, Unit, check, end, forked, together, with_pgm)
from seqrig import cexpr, project

ON = [(P_PGM, 90), (P_PGMCH, 3)]


def messages(b):
    """a serial stream as its receiver takes it -> [(status, data ..)], or where it is not whole messages"""
    out, i = [], 0
    while i < len(b):
        n = {0xC0: 1, 0xD0: 1}.get(b[i] & 0xF0, 2) if 0x80 <= b[i] < 0xF0 else 0 if b[i] >= 0xF8 else None
        if n is None or i + n >= len(b) + (n == 0) or any(x & 0x80 for x in b[i + 1:i + 1 + n]):
            return "torn", i, b[max(0, i - 6):i + 6].hex()
        if b[i] < 0xF8:
            out.append(tuple(b[i:i + 1 + n]))
        i += 1 + n
    return out


def events(b):
    """a USB stream: [(status, data ..)] of its four-byte events, or where one is not"""
    out = []
    for i in range(0, len(b), 4):
        c, st, *d = b[i:i + 4]
        if len(d) != 2 or c != (0xF if st >= 0xF8 else st >> 4):
            return "torn", i, b[i:i + 4].hex()
        if st < 0xF8:
            out.append((st, *d[:1 if st & 0xF0 == 0xC0 else 2]))
    return out


def heard(u):
    a, b, usba, comp = u.went()
    return messages(a), messages(b), events(usba), events(comp)


PC = [(0xC2, 89)]


def where():
    u, r = Unit().listen(), {}
    u.tools()
    for thru in (0, 1, 2):
        for usb in (0, 1):
            u.turn(P_MIDIOUT, thru), u.turn(P_USBOUT, usb)
            u.gets(u.base) if (thru, usb) == (0, 0) else None
            u.tools()
            u.turn(P_PGM, 1), u.turn(P_PGMCH, 3)
            u.wait(260)
            u.quiet()
            u.turn(P_PGM, 90)
            u.wait(260)
            r[thru, usb] = heard(u)
    return r


def when():
    u, r = Unit().listen(), {}
    u.tools()
    u.turn(P_PGMCH, 9)
    u.wait(260)
    r["off"] = u.programs()
    for v in range(1, 91):                                             # a fast turn: a step every 16 ms
        u.turn(P_PGM, v)
        u.step(4, 0)
    r["turning"] = u.programs()
    t = u.s.blocks
    u.wait(400)
    r["fast"] = u.programs(), [round((b - t) * 8 / 3) for b, _, m, _, _ in u.sends if m[0] & 0xF0 == 0xC0]
    u.quiet()
    for v in (91, 92, 93):                                             # a step now and then
        u.turn(P_PGM, v)
        u.wait(260)
    r["slow"] = u.programs()
    u.quiet()
    u.turn(P_PGM, 94), u.turn(P_PGM, 93)
    u.wait(260)
    r["back"] = u.programs()
    u.quiet()
    u.turn(P_PGM, 0)
    u.wait(260)
    r["to off"] = u.programs()
    u.turn(P_PGMCH, 3), u.wait(260)
    r["under off"] = u.programs()
    u.turn(P_PGM, 90), u.wait(260)
    r["on"] = u.programs()
    return r


def loads():
    u, r = Unit().listen(), []
    for pgm, ch in ((90, 3), (90, 3), (90, 4), (None, None), (90, 4), (7, 4)):
        u.quiet()
        u.gets(with_pgm(u.base, pgm, ch))
        r.append(u.programs())
    return r


def note(u, k):
    """a note as the audio task sends the unit's own (0x0804D004), its own place flags"""
    at = SCRATCH + 0x740
    u.uc.mem_write(at, bytes((0x90, k & 0x7F, 100, 0, 3)))
    assert u.s.call(SEND, MIDI, at, u.r8(ENGINE + 0xA68B), u.r8(ENGINE + 0xA68D), on="audio")[0]


def whole():
    """pgm_look stopped at each instruction it has with interrupts on: the audio task comes, with a note to send"""
    u = Unit().listen()
    u.tools()
    u.turn(P_USBOUT, 1)
    u.gets(with_pgm(u.base, 90, 3))
    uc, s, e = u.uc, u.s, u.e
    j = s.call(u.S["j3_block"])[1]
    look, code = u.S["pgm_look"] & ~1, []
    open_, writes = [], []
    h = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, n, d: code.append((a, e.primask)))
    h2 = uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc_, acc, a, n, v, d: (writes if e.primask else open_).append(a), begin=MIDI, end=MIDI_END)

    def sent():
        uc.mem_write(j + cexpr("J3_PGM") + 4, bytes(4))
        e.primask = 0                                                   # (stock's `cpsie i` is not seen by emu.py's stand-in)
    sent()
    uc.ctl_flush_tb()
    u.gui(look, j)
    uc.hook_del(h), uc.hook_del(h2)
    uc.ctl_flush_tb()
    in_it = lambda k: e.r16(code[k - 1][0]) >> 8 == 0xBF                                                             # noqa: E731
    stops = [k for k, (a, masked) in enumerate(code) if not masked and k and not in_it(k)]     # (Unicorn does not stop inside an IT block)
    r = dict(ran=len(code), held=sum(masked for _, masked in code), open=[hex(a) for a in open_], writes=len(writes), after=e.primask)
    u.step(3, 0)
    r["streams"] = []
    for n, k in enumerate(stops):
        u.quiet()
        sent()
        note(u, 2 * n)                                                  # one waiting before it
        e.primask = 0
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
        uc.reg_write(UC_ARM_REG_LR, fwrig.RET | 1)
        uc.reg_write(UC_ARM_REG_R0, j)
        want, at = code[k][0], [0]

        def stop(uc_, a, size, d):
            at[0] += 1
            if at[0] == k + 1:
                uc_.emu_stop()
        h = uc.hook_add(UC_HOOK_CODE, stop)
        uc.ctl_flush_tb()
        s.running = "gui"
        uc.emu_start(look | 1, fwrig.RET, count=100000)
        uc.hook_del(h)
        uc.ctl_flush_tb()
        here = uc.reg_read(UC_ARM_REG_PC)
        ctx = uc.context_save()
        s.running = None
        note(u, 2 * n + 1)                                              # ... and one of the block that comes in between
        assert s.audio_block(), s.b.crashes
        uc.context_restore(ctx)
        s.running = "gui"
        uc.emu_start(here | 1, fwrig.RET, count=100000)
        s.running = None
        end_ = uc.reg_read(UC_ARM_REG_PC)
        uc.context_restore(saved)
        u.step(3, 0)
        r["streams"].append((0 <= here - want <= 4 and end_ == fwrig.RET, 2 * n, heard(u)))       # (mrs and cpsid, which the rig runs
    return r                                                                                       # itself, are done by then)


def cost(xml):
    """a pad and a sequence playing -> the bytes of 160 blocks, the instructions of each, pgm_look's in a GUI frame"""
    u = Unit().listen()
    u.gets(xml)
    u.wait(260)
    s, uc, n, looks = u.s, u.uc, [0], []
    look = u.S["pgm_look"] & ~1
    uc.hook_add(UC_HOOK_BLOCK, lambda uc_, a, size, d: n.__setitem__(0, n[0] + size) if s.running is None else None)
    uc.hook_add(UC_HOOK_CODE, lambda uc_, a, size, d: looks.append(a), begin=look, end=look + 0xFF)
    uc.ctl_flush_tb()
    s.pad_msg(0x42, 0, 0, 60, 127)
    out, per, frame = b"", [], []
    for k in range(160):
        n[0] = 0
        assert s.audio_block() and s.disk_step(), s.b.crashes
        per.append(n[0])
        out += s.out()
        if k % 6 == 5:
            looks.clear()
            assert s.gui_frame(), s.b.crashes
            frame.append(len(looks))
    return hashlib.sha256(out).hexdigest(), len(set(out)), per, frame, u.eq()[22:]


def main():
    if "J3_PGM " not in open("src/core/j3.h").read():
        check("PGM Out is in this build", False)
        end()
    base = forked(lambda: Unit().base)
    a = project(base, {}, 120)
    w, t, l, x, none, some = together([(where, ()), (when, ()), (loads, ()), (whole, ()), (cost, (a,)), (cost, (with_pgm(a, 90, 3),))])
    for (thru, usb), got in w.items():
        name = ("Enabled", "MIDI In Thru", "USB Dvc Thru")[thru]
        check(f"MIDI Out {name}, USB Dev Out {'on: both jacks, the USB-A jack and the computer' if usb else 'off: both jacks, no USB'}: C2 59, once",
              got == (PC, PC, PC, PC) if usb else got == (PC, PC, [], []), got)

    check("PGM Out Off: turning the channel sends nothing", t["off"] == [], t["off"])
    check("90 steps, one every 16 ms or so: nothing while it turns", t["turning"] == [], t["turning"])
    check("... then the one it stops on, 200 ms after", t["fast"][0] == [(9, 90)] and 150 <= t["fast"][1][0] <= 230, t["fast"])
    check("a step at a time: each", t["slow"] == [(9, 91), (9, 92), (9, 93)], t["slow"])
    check("one step away and back: the same value again, once", t["back"] == [(9, 93)], t["back"])
    check("turned to Off: nothing; the channel under Off: nothing", t["to off"] == t["under off"] == [], (t["to off"], t["under off"]))
    check("... on again: once, on the channel it has now", t["on"] == [(3, 90)], t["on"])
    check("projects: 90 on 3; the same again; 90 on 4; none; 90 on 4 again (the last one sent); 7 on 4",
          l == [[(3, 90)], [], [(4, 90)], [], [], [(4, 7)]], l)

    check(f"nothing in stock's MIDI object is written with interrupts on ({x['writes']} writes, all with them off), and they are on again after",
          not x["open"] and x["writes"] > 8 and not x["after"], x["open"][:6])
    check(f"interrupts are off for {x['held']} of its {x['ran']} instructions", 20 < x["held"] < 130, x["held"])
    bad = [(k, g) for ok, k, g in x["streams"] if not ok or any(sorted(p) != sorted([(0x90, k & 127, 100), (0x90, k + 1 & 127, 100)] + PC) for p in g)]
    check(f"the audio task in between at each of the other {len(x['streams'])}, sending notes: four streams of whole messages, each once", len(x["streams"]) > 20 and not bad, bad[:3])

    check("160 blocks with a pad playing: the same bytes with and without it, and not silence", none[0] == some[0] and none[1] > 200, (none[:2], some[:2]))
    check(f"... each block the same code run ({max(none[2]):,} bytes of it at most)", none[2] == some[2], [(i, p, q) for i, (p, q) in enumerate(zip(none[2], some[2])) if p != q][:5])
    check("a GUI frame of a project without the two: never in it", not any(none[3]) and none[4] == [], none[3])
    check(f"... with them, settled: {max(some[3])} instructions, under 70", 0 < max(some[3]) < 70 and some[4] == ON, some[3:])
    end()


if __name__ == "__main__":
    sys.exit(main())
