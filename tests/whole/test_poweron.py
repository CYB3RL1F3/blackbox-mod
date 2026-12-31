"""Every door to the .clip / .seq state, on a unit whose RAM holds noise at power-on (fwrig.py: Boot.power_on), as the real one's
does. Stock's permanent allocator FUN_0804436c clears nothing; the first test build of 2.8 read zeros into its new block and
crashed at 0x080aec62 (saveload_ui.c box_off, a widget's parent that was noise) at each of these, each the first thing done
after a boot: INFO on an empty pad (its Record page takes the state for CLIP's button), LOAD on the Sequence Grid, SAVE and LOAD of
a pad's Mode list, SAVE of a sequence. Three different noises.
Checked: the screen each one opens, 40 frames after it with nothing crashed and no wild read; the state zero when it is handed out
but for what its own code has written since (sl_perm's return, looked at there); the holding patterns' block too.
2.10, a whole page's files (grp_ui.c, clipgrp.c, seqgrp.c): LOAD and SAVE of the Pads page, SAVE of the Sequence Grid (its LOAD is the one
above), both SAVEs up to their Enter; and the grid's UNDO, which asks for a group's first.
2.11: COLOR of both pages, whose menu keeps its state there too; FILE on an FX's page, its SAVE and its LOAD; UNDO on the Pads page, its
button and what is under it: nothing to undo, and no memory taken to say so; the grid's UNDO through its own message.
2.9, the pads' second pages (page2.c, padfx.c): Main+ of an empty pad, its MOD page, a CC learnt there on Filter, LFO+ of a
Granular pad, and (2.10) the delay's Mode turned to Normal, TIME and its MOD page: the same, struct pf cleared when its address is made known.
2.11: the MOD page of Reverse (POS) on an empty pad, a CC learnt there; struct rv (revmod.h) in that same block, cleared too; a project
whose first pad is a Clip with a slot on Reverse, or with nothing on it, played: the reader's gate (stretch.h aud.slip) and what is behind it.
2.12, MAC1 .. MAC4 (macro.c): Mute, its four bars dark and empty; a bar of Solo dragged; a macro's MOD page, its List; a CC learnt there: struct mac (j3.h
J3_MAC) zero when the GUI has started, the engine's four sources at 0, as nothing else ever writes them.
2.13, the LFO of a macro (maclfo.c): Source turned to LFO on a macro's MOD page, its "...": the page, its 12,848 bytes zero when stock's
code sets it up, one of its knobs turned. In struct mac the four LFOs are what the first frame makes of them (macro_lfos), the rest zero.
2.13, SCRIPT (scr_ui.c): the Script row of a pad's MOD page pressed: the browser, a file chosen there, back; a file in error, its box and its
sign: the state, SCRIPT's own block and what else is taken, zero when it is handed out.
2.12, a Granular pad (grain.c): Gran+; Freeze turned, then the MOD page of Scan: struct gr in struct pf's block, cleared with it; struct txm too
(txmod.c), and a Clip with a Speed, on Texture, with slots on its two rows, played.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import itertools
import multiprocessing
import os
import struct

import fwrig

APP, GUI_PTR = fwrig.APP, 0x24002E6C
SCR_PADS, SCR_RECORD, SCR_BROWSER, SCR_KB, SCR_GRID, SCR_FX = 2, 4, 8, 0x10, 0x2C, 0x23


def door(job):
    name, seed = job
    os.environ["FW_NOISE"] = str(seed)
    src = open("tests/pads/test_emptypad.py").read()
    ns = {"__name__": "rig", "__file__": os.path.abspath("tests/pads/test_emptypad.py")}
    exec(compile(src[:src.index("\nu = Unit(True)")], "test_emptypad.py (its rig)", "exec"), ns)
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0
    try:
        u = ns["Unit"](True)
        e, uc, taken = u.e, u.uc, []

        def perm(uc_, a, sz, _):
            size, back = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_LR) & ~1

            def out(uc_, a, sz, _):
                at = uc.reg_read(UC_ARM_REG_R0)
                taken.append((size, not any(uc.mem_read(at, size))))
            uc.hook_add(UC_HOOK_CODE, out, begin=back, end=back)
        if "sl_perm" in e.sym:
            uc.hook_add(UC_HOOK_CODE, perm, begin=e.sym["sl_perm"] & ~1, end=e.sym["sl_perm"] & ~1)
            uc.ctl_flush_tb()
        gui = e.r32(GUI_PTR) & 0xFFFFFFFF
        view = lambda: e.r32(gui + 0x2B4) & 0xFFFFFFFF
        if name == "INFO on an empty pad":
            u.open_record(0, 3)
        elif name == "LOAD on the Sequence Grid":
            u.screen_to(SCR_GRID)
            u.tcall(e.sym["slu_seq_browser"], view(), 0x100)
        elif name == "SAVE of a pad":
            u.tcall(e.sym["slu_save"], view(), 0, 0)
        elif name == "LOAD of a pad":
            u.tcall(e.sym["slu_clip_browser"], view(), 0)
        elif name == "LOAD of the Pads page":
            u.screen_to(SCR_PADS)
            u.tcall(e.sym["slu_pads_browser"], view(), 0)
        elif name == "SAVE of the Pads page":
            u.screen_to(SCR_PADS)
            u.tcall(e.sym["slu_grp_save"], view(), 0)
        elif name == "SAVE of the whole Sequence Grid":
            u.screen_to(SCR_GRID)
            u.tcall(e.sym["slu_grp_save"], view(), 1)
        elif name in ("COLOR of the Pads page", "COLOR of the Sequence Grid"):
            u.screen_to(SCR_PADS if "Pads" in name else SCR_GRID)
            u.tcall(e.sym["slu_color"], view(), 0x33 if "Pads" in name else 0x133)
        elif name.endswith("an FX's page"):
            uc.mem_write(APP + 0x28, b"\x40\x03")                 # FX 4's cell is the one picked
            u.screen_to(SCR_FX)
            u.tcall(e.sym["slu_fx_menu"], view())
            u.steps(4)
            if not name.startswith("FILE"):                      # its button, released (saveload_ui.c struct ui3's answer)
                uc.mem_write((u.tcall(e.sym["sl_state"], 0) & 0xFFFFFFFF) + 0xE01, b"\1" if "SAVE" in name else b"\2")
        elif name == "UNDO on the Sequence Grid":
            u.screen_to(SCR_GRID)
            for f in ("sg_undo", "sf_undo"):
                assert u.tcall(e.sym[f]) in (0, None), f
        elif name == "UNDO's button on the Sequence Grid":
            u.screen_to(SCR_GRID)
            uc.mem_write(fwrig.SCRATCH + 0x900, struct.pack("<HHIHHIII", 2, 0, 0x080CFBA4, 0, 0, 0x11E, 0, 0))
            for _ in range(2):
                u.tcall(e.r32((e.r32(view()) & 0xFFFFFFFF) + 0x30) & 0xFFFFFFFE, view(), fwrig.SCRATCH + 0x900)
            pool = e.r32(APP + 0x1840 + 0x7240)
            assert pool == 0, f"{pool} notes"
        elif name == "UNDO on the Pads page":
            u.screen_to(SCR_PADS)
            for f in ("slu_undo", "grp_light"):
                u.tcall(e.sym[f])
            assert u.tcall(e.sym["sl_undo"]) in (0, None) and u.tcall(e.sym["sl_undo_is"]) in (0, None)
        else:
            u.screen_to(SCR_GRID)
            u.tcall(e.sym["slu_save"], view(), 1, 0x100)
        u.steps(40)
        if name in ("SAVE of the Pads page", "SAVE of the whole Sequence Grid"):                 # Enter
            f = "cg_snap" if "Pads" in name else "sg_snap"
            u.tcall(e.sym[f], 0 if "Pads" in name else 0x100)
            u.steps(4)
        if name == "SAVE of a sequence" and "sf_snap" in e.sym:      # Enter: the holding patterns
            u.tcall(e.sym["sf_snap"], 0x100)
            u.steps(4)
        return name, seed, u.screen(), taken, u.s.b.crashes + u.s.b.wild, ""
    except Exception as ex:
        return name, seed, None, [], [], f"{type(ex).__name__} {ex}"[:300]


def second(job):
    """the doors of the pads' second pages -> (its name, the noise, what it opened, whether struct pf was zero, faults, an error)"""
    name, seed = job
    os.environ["FW_NOISE"] = str(seed)
    try:
        import page2rig as rig
        from unicorn import UC_HOOK_MEM_WRITE

        class First(rig.Unit):
            """the boot's own project, but where the door needs a Granular pad, or stock's Learn (it hears no CC before a load)"""
            def load(self, x):
                if name.startswith(("LFO+", "a CC", "Gran", "Freeze")):
                    super().load(x)
        zero = []
        at = lambda e: e.sym["j3_block_b2"] | 1
        u = First()
        size, one = rig.cvalue("offsetof(struct pf, seen) + sizeof(struct pf_seen) * 16", "padfx.h"), rig.cvalue("sizeof(struct pf_pad)", "padfx.h")
        pads, par = rig.cvalue("offsetof(struct pf, p)", "padfx.h"), rig.cvalue("offsetof(struct pf_pad, par)", "padfx.h")
        rv, rvs = rig.cvalue("offsetof(struct pf, rv)", "padfx.h"), rig.cvalue("sizeof(struct rv)", "padfx.h")
        rvp, rvone = rig.cvalue("offsetof(struct rv, p) + offsetof(struct rv_pad, par)", "padfx.h"), rig.cvalue("sizeof(struct rv_pad)", "padfx.h")
        gr, grs = rig.cvalue("offsetof(struct pf, gr)", "padfx.h"), rig.cvalue("sizeof(struct gr)", "padfx.h")
        grp, grone = rig.cvalue("offsetof(struct gr, p) + offsetof(struct gr_pad, par)", "padfx.h"), rig.cvalue("sizeof(struct gr_pad)", "padfx.h")
        rng = rig.cvalue("offsetof(struct gr, rng)", "padfx.h")
        tx, txs = rig.cvalue("offsetof(struct pf, tx)", "padfx.h"), rig.cvalue("sizeof(struct txm)", "padfx.h")
        txp, txone = rig.cvalue("offsetof(struct txm, p) + offsetof(struct txm_pad, par)", "padfx.h"), rig.cvalue("sizeof(struct txm_pad)", "padfx.h")
        cell = u.s.call(at(u.e))[1] + rig.cvalue("J3_PF", "padfx.h")
        early = u.r32(cell)                                     # (0 .. 2: padfx.h pf_state; its address: taken by the load)

        def known(uc, acc, a, n, v, _):
            """struct pf's address stored: all of it zero, but the settings' sums (pf_par: the knob x 1, one entry, the top)"""
            v &= 0xFFFFFFFF
            if v < 3 or u.r32(cell) > 2:                        # (bit 0 of the address, later: the GUI sleeps, PF_DOZE)
                return
            b = bytearray(uc.mem_read(v, size))
            for o in (pads + p * one + par + 0x34 * k + w for p in range(16) for k in range(rig.cvalue("PF_N", "padfx.h")) for w in (0, 4, 0x24, 0x2C)):
                b[o:o + 4] = bytes(4)
            r = bytearray(uc.mem_read(v + rv, rvs))
            for o in (rvp + p * rvone + w for p in range(16) for w in (0, 4, 0x24, 0x2C)):                   # (its rows, the same)
                r[o:o + 4] = bytes(4)
            g = bytearray(uc.mem_read(v + gr, grs))
            for o in (grp + p * grone + 0x34 * k + w for p in range(16) for k in range(rig.cvalue("GR_N", "padfx.h")) for w in (0, 4, 0x24, 0x2C)):
                g[o:o + 4] = bytes(4)
            g[rng:rng + 4] = bytes(4)                           # (its random numbers' first one)
            t = bytearray(uc.mem_read(v + tx, txs))
            for o in (txp + p * txone + 0x34 * k + w for p in range(16) for k in range(2) for w in (0, 4, 0x24, 0x2C)):
                t[o:o + 4] = bytes(4)
            zero.append(not any(b) and not any(r) and not any(g) and not any(t))
        u.uc.hook_add(UC_HOOK_MEM_WRITE, known, begin=cell, end=cell + 3)
        u.uc.ctl_flush_tb()
        got = None

        def closed(page):
            """a second page alone takes no memory, and once it is closed the frames have nothing of 2.9's to look at"""
            up = u.r32(cell)
            u.press(page)
            return up == 2 and u.up() == 0 and u.r32(cell) == 0 and not zero
        if "Reverse" in name:                                   # Pos, its row picked by the encoder that goes through them
            u.show("empty", 1)
            rows = u.pv + 0xD50
            row = [u.r16(rows + 0x40C + i * 0x328) for i in range(u.r32(rows + 0x9868))].index(0x6C)
            for _ in range(40):
                d = row - u.r32(rows + 0x986C)
                if not d:
                    break
                u.enc(2, 200 if d > 0 else -200)
            got = u.r8(rows + 0x403 + row * 0x328) == 1 and u.r32(cell) == 0
            u.key(0xC)
            got = got and u.scr() == 0x13 and u.title() == "MOD: Reverse" and len(zero) == 1
        elif name.startswith("Gran+"):                          # 2.12, grain.c
            u.show("granular", 3)
            u.press(3)
            got = u.names()[:5] == ["PITCHRND", "SCALE", "LEVELRND", "SPACERND", "GLIDE"] and u.vals()[:5] == [0] * 5 and u.bar()[2] == ["Gran+"] and u.r32(cell) == 2
            u.press(3)                                          # (Gran has two knobs of ours too: looked at while it is up)
            got = got and u.up() == 0 and u.names()[6:] == ["FREEZE", "SCAN"] and u.r32(cell) == 2
            u.press(0)
            got = got and u.r32(cell) == 0 and not zero
        elif name.startswith("Freeze"):
            u.show("granular", 3)
            got = u.names()[6:] == ["FREEZE", "SCAN"] and u.vals()[6:] == [0, 0] and u.r32(cell) == 2 and not zero
            u.on(u.knob(6))
            u.enc(2, 4000)
            got = got and u.vals()[6] > 50 and len(zero) == 1
            u.on(u.knob(7))
            u.key(0xC)
            got = got and u.scr() == 0x13 and u.title() == "MOD: Scan" and len(zero) == 1
        elif name.startswith("LFO+"):
            u.show("granular", 2, 1)
            got = u.names() == rig.LFO2 and u.bar()[2] == ["LFO+"] and closed(2)
        else:
            u.show("empty", 0, 1)
            got = u.names() == rig.MAIN3 and u.vals() == rig.DEF3 and \
                (u.texts()[7], u.texts()[4]) == ("Off", "500 ms")   # (the delay's Mode, Off by default: its knob is TIME)
            if name == "Main+ of an empty pad":
                got = got and closed(0)
            elif name.startswith("the delay's Mode"):
                u.on(u.knob(7))
                for _ in range(9):
                    if u.vals()[7] == 1:
                        break
                    u.enc(3, 200)
                got = got and (u.names(), u.vals()[4], u.texts()[4], u.texts()[7]) == (rig.MAIN3, rig.TIME_DEF, "500 ms", "Normal")
                u.on(u.knob(4))
                u.key(0xC)
                got = got and u.scr() == 0x13 and u.title() == "MOD: Delay Time" and len(zero) == 1
            else:
                u.on(u.knob(3))                                 # Filter
                u.key(0xC)
                got = got and u.scr() == 0x13 and u.title() == "MOD: Filter 2" and len(zero) == 1     # (there before a slot is)
        if name.startswith("a CC"):
            u.on(u.gui + rig.MV + 0x9E54)                       # Learn
            u.midi(0xB0, 20, 1)
            u.key(7)
            u.midi(0xB0, 20, 127)
            now = dict(u.entries())
            got = got and len(zero) == 1 and ((u.slots().get((0x6C, 0)), now.get(0x6C)) == ((0x8000 | 20, 1000), 0) if "Reverse" in name
                                              else now.get(rig.IDS2[3]) in (1, 2))      # (no sample: like Start, the row waits for one)
        u.steps(40)
        return name, seed, got, zero + [early < 3], u.s.b.crashes + u.s.b.wild, ""
    except Exception as ex:
        return name, seed, None, [], [], f"{type(ex).__name__} {ex}"[:300]


def clip(job):
    """a project with one Clip pad, played: -> as second()"""
    name, seed = job
    os.environ["FW_NOISE"] = str(seed)
    try:
        import revrig as rig
        slot = [("clipsize", "modwheel", 0, 500), ("clipscat", "lfo2", 1, 500)] if "Texture" in name else [("reverse", "velocity", 0, 1000)] if "slot" in name else []
        n = 24000
        u = rig.Clips({"n.wav": rig.UPWAV(n)}, {0: ("n.wav", dict(rig.CLIP), slot)})
        u.play()
        if "Texture" in name:                                   # struct spd_bank, noise until the first pad that has it
            u.set(0, 0x4F, 2)
            u.set(0, 0x14C, 4)
            at = u.r32((u.s.call(u.sym["master_block_b2"] | 1)[1] & 0xFFFFFFFF) + rig.cvalue("STR_PTR_OFFSET", "stretch.h")) + rig.cvalue("offsetof(struct str_bank, sp)", "stretch.h")
            one, first = rig.cvalue("sizeof(struct spd_pad)", "stretch.h"), rig.cvalue("offsetof(struct spd_bank, p)", "stretch.h")
            rest = [bytes(u.uc.mem_read(at + first + k * one, one)) for k in range(1, 16)]
            zero = [rest == [rest[0]] * 15 and sorted(set(rest[0])) == [0, 5]]      # (5: x1, where each pad's Speed is)
            u.run(500, {0: lambda: u.note(60, 100, p=0)})
            st = [g for g in u.got if g[1] == 0]
            got = len(st) > 400 and max(float(abs(g[7]).max()) for g in st) < 1.3 and max(g[3] for g in st) > 23000
            got = got and u.r32(u.pf() + rig.cvalue("offsetof(struct pf, tx)", "padfx.h")) == 1       # (its slots play: txmod.c)
            u.steps(40)
            return name, seed, got, zero, u.s.b.crashes + u.s.b.wild, "" if got else repr((len(st), st[-1][3] if st else 0))
        got = []
        for v in (127, 100):
            got.append(rig.starts(u.go(0, 60, vel=v), rig.UP(n)))
            u.run(120, {0: lambda: u.note(60, 0, p=0, on=0)})
        got = got == ["R" if slot else "F", "F"] and u.slip() == len(slot)
        zero = []
        if slot:                                                # the other pads' part of struct slip_bank
            at, one = u.rv("slip") + rig.cvalue("offsetof(struct slip_bank, p)", "stretch.h"), rig.cvalue("sizeof(struct slip_pad)", "stretch.h")
            zero.append(not any(u.uc.mem_read(at + one, 15 * one)))
        else:
            zero.append(u.pf() == 0)                            # (no memory taken)
        u.steps(40)
        return name, seed, got, zero, u.s.b.crashes + u.s.b.wild, ""
    except Exception as ex:
        return name, seed, None, [], [], f"{type(ex).__name__} {ex}"[:300]


def macro_lfos():
    """struct mac's LFOs as the first frame leaves them (2.13, macro.c read_lfo), {its field: the bytes}: the settings of a
    project that says nothing, and the two numbers of Random and of Drift, drawn one after the other from 0"""
    seed, drawn = 0, []
    for _ in range(8):
        seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
        drawn.append((seed - (seed >> 31 << 32)) / 2 ** 31)
    lfos = [struct.pack("<IfIff4BI", 0, 0, 0, *drawn[2 * k:2 * k + 2], 5, 5, 0, 0, 0) for k in range(4)]
    return {"lfo": b"".join(lfos), "random": struct.pack("<I", seed), "lfo_read": struct.pack("<4i", 1, 1, 1, 1)}


def macro(job):
    """MAC1 .. MAC4's doors: -> as second()"""
    name, seed = job
    os.environ["FW_NOISE"] = str(seed)
    try:
        import macrig as rig

        class First(rig.Screen):
            """the boot's own project, but where Learn is wanted (it hears no CC before a load)"""
            def load(self, x):
                if "CC" in name:
                    super().load(x)
        u = First()
        at, n = u.j3 + rig.P2.cvalue("J3_MAC", "j3.h"), rig.P2.cvalue("sizeof(struct mac)", "macro.h")
        mac = bytearray(u.uc.mem_read(at, n))
        names, end = (rig.P2.cvalue(f"offsetof(struct mac, {f})", "macro.h") for f in ("names", "knob"))
        mac[names:end] = bytes(end - names)                     # (the two Source lists' names, there from the first frame,
        own = rig.P2.cvalue("offsetof(struct mac, ownnames)", "macro.h")
        size = rig.P2.cvalue("sizeof(((struct mac *)0)->ownnames)", "macro.h")
        mac[own:own + size] = bytes(size)                       # .. and a macro's own, 2.13)
        lfos = True
        for field, want in macro_lfos().items():
            place = rig.P2.cvalue(f"offsetof(struct mac, {field})", "macro.h")
            lfos = lfos and mac[place:place + len(want)] == want
            mac[place:place + len(want)] = bytes(len(want))
        zero = [not any(mac), lfos, [u.heard(k) for k in range(4)] == [0.0] * 4]
        if name.startswith("Mute"):
            got = u.to() == (0x2F, 1, 0) and [u.r32(at + rig.P2.cvalue("offsetof(struct mac, drawn)", "macro.h") + 4 * k) for k in range(4)] == [1 << 31] * 4 and u.row2() == [0] * 4
        elif name.startswith("a bar"):
            u.to(1)
            for up in (40, 70, 200):
                u.finger(1, u.spot(3, up), 2)
            u.finger(1, None, 30)
            got = (u.row2(), u.bright(), u.scr()) == ([0, 0, 0, 1000], 0, 0x2F)
            for _ in range(30):
                u.s.audio_block()
            got = got and [u.heard(k) for k in range(4)] == [0.0, 0.0, 0.0, 1.0]
        else:
            u.to()
            u.dots(1 if "CC" in name else 3)
            got = (u.scr(), u.title()) == (0x13, "MOD: MAC2" if "CC" in name else "MOD: MAC4")
            if "CC" in name:
                u.on(u.gui + rig.P2.MV + 0x9E54)                # Learn
                u.midi(0xB0, 20, 1)
                u.key(7)
                u.midi(0xB0, 20, 127)
                got = got and (u.scr(), u.row2()) == (0x2F, [0, 1000, 0, 0]) and u.fxslots(rig.EQ) == [(1000, 0x8000 | 20, 0xC6, 0)]
            elif "LFO" in name:
                def set_up(uc, *_):                             # (stock's code that sets the page's knobs up)
                    zero.append(not any(uc.mem_read(u.e.arg(0) & 0xFFFFFFFF, 0x3230)))
                u.uc.hook_add(rig.P2.UC_HOOK_CODE, set_up, begin=0x080A8428, end=0x080A8428)
                u.uc.ctl_flush_tb()
                for _ in range(2):
                    u.enc(1, 440, 3)
                got = got and u.fxslots(rig.EQ) == [(0, 4, 0xDE, 0)]
                u.tap(296, 165, 6)
                got = got and (u.scr(), u.title(), len(zero)) == (0x13, "MAC4 LFO", 4)
                for _ in range(2):
                    u.enc(0, 440, 3)
                knobs = u.r32(at + rig.P2.cvalue("offsetof(struct mac, page)", "macro.h")) + 0x40
                texts = [u.cstr(knobs + 0x3D0 * i + 0xD1) for i in range(4)]
                got = got and texts == ["Sqr+", "1 bar", "Free", "0.0%"]
            elif "List" in name:
                u.on(u.gui + rig.P2.MV + 0x3AC, 8)
                up, none = u.title(), len(set(u.pic()[60 * rig.W:])) == 2       # (one line in one ink: nothing listens yet)
                u.key(7)
                got = got and (up, none, u.title()) == ("MAC4 moves", True, "MOD: MAC4")
        u.steps(40)
        return name, seed, got, zero, u.s.b.crashes + u.s.b.wild, "" if got else repr((u.scr(), u.title(), u.row2(), u.fxslots(rig.EQ)))
    except Exception as ex:
        return name, seed, None, [], [], f"{type(ex).__name__} {ex}"[:300]


def script(job):
    """the Script row's doors: -> as second()"""
    name, seed = job
    os.environ["FW_NOISE"] = str(seed)
    try:
        import scruirig as rig

        class First(rig.ScriptScreen):
            """the boot's own project"""
            def load(self, x):
                pass
        u = First({"\\Scripts\\a.ts": rig.L.LIGHT, "\\Scripts\\bad.ts": rig.L.UNKNOWN})
        zero, uc, code = [], u.uc, rig.P2.UC_HOOK_CODE

        def taken(uc_, a, sz, _):
            size, back = u.e.arg(0) & 0xFFFFFFFF, uc.reg_read(rig.P2.UC_ARM_REG_LR) & ~1
            uc.hook_add(code, lambda *_: zero.append(not any(uc.mem_read(u.e.arg(0) & 0xFFFFFFFF, size))), begin=back, end=back)
        for name_ in ("sl_perm", "scr_take_block"):
            uc.hook_add(code, taken, begin=u.e.sym[name_] & ~1, end=u.e.sym[name_] & ~1)
        uc.ctl_flush_tb()
        u.open_mod(0x00, 0xC8)
        u.pick_source(0, "SCRIPT")
        u.press_row(1)
        got = (u.scr(), u.folder(), u.entries()) == (rig.SCR_BROWSER, "\\Scripts", ["a.ts", "bad.ts"])
        if "chosen" in name:
            wrong = "in error" in name
            u.take_file("bad.ts" if wrong else "a.ts")
            u.until(lambda: u.scr() != rig.SCR_BROWSER)
            u.steps(5)
            lines = u.message() or []
            got = got and (u.scr(), u.rows()[1][2], len(lines), u.sign_there(1) > 100) == (
                (rig.SCR_MOD, "bad", 4, True) if wrong else (rig.SCR_MOD, "a", 0, False))
        u.steps(40)
        return name, seed, got and bool(zero), zero, u.s.b.crashes + u.s.b.wild, "" if got else repr((u.scr(), u.rows()))
    except Exception as ex:
        return name, seed, None, [], [], f"{type(ex).__name__} {ex}"[:300]


CLIP = ["a Clip with a slot on Reverse, played", "a Clip with nothing on Reverse, played", "a Clip turned to x1/2 on Texture, a slot on Grain Size and Scatter, played"]
SECOND = ["Main+ of an empty pad", "the MOD page of its Filter", "a CC learnt there on Filter", "LFO+ of a Granular pad",
          "the delay's Mode turned to Normal on an empty pad: TIME, its MOD page", "the MOD page of Reverse on an empty pad",
          "a CC learnt there on Reverse", "Gran+ of a Granular pad", "Freeze turned on a Granular pad, the MOD page of Scan"]
MACRO = ["Mute with its four bars", "a bar of Solo dragged", "the MOD page of MAC4", "the List of MAC4", "a CC learnt on MAC2",
         'the LFO of MAC4, by its "..."']
SCRIPT = ["the Script row of a pad's MOD page, pressed", "a script chosen there", "a script in error chosen there"]
WANT = {"INFO on an empty pad": SCR_RECORD, "LOAD on the Sequence Grid": SCR_BROWSER, "SAVE of a pad": SCR_KB,
        "LOAD of a pad": SCR_BROWSER, "SAVE of a sequence": SCR_KB, "LOAD of the Pads page": SCR_BROWSER, "SAVE of the Pads page": SCR_KB,
        "SAVE of the whole Sequence Grid": SCR_KB, "UNDO on the Sequence Grid": SCR_GRID,
        "COLOR of the Pads page": SCR_PADS, "COLOR of the Sequence Grid": SCR_GRID,
        "FILE on an FX's page": SCR_FX, "SAVE on an FX's page": SCR_KB, "LOAD on an FX's page": SCR_BROWSER,
        "UNDO's button on the Sequence Grid": SCR_GRID, "UNDO on the Pads page": SCR_PADS}
BLOCKS = {"SAVE of a sequence": 2, "UNDO on the Sequence Grid": 0, "UNDO's button on the Sequence Grid": 0, "UNDO on the Pads page": 0}
if __name__ == "__main__":
    fails = 0
    with multiprocessing.get_context("spawn").Pool(3) as pool:
        for name, seed, screen, taken, bad, err in pool.imap(door, [(n, s) for n in WANT for s in (1, 2, 3)]):
            blocks = BLOCKS.get(name, 1)
            ok = not err and screen == WANT[name] and not bad and len(taken) == blocks and all(z for _, z in taken)
            print(("PASS " if ok else "FAIL ") + f"{name}, the first thing after a boot (noise {seed}): screen {WANT[name]:#x}, its "
                  f"memory zeroed ({blocks} block{'s' if blocks != 1 else ''}), 40 frames, no crash"
                  + ("" if ok else f"  [{screen} {taken} {bad[:3]} {err}]"), flush=True)
            fails += not ok
        for name, seed, got, zero, bad, err in itertools.chain(pool.imap(second, [(n, s) for n in SECOND for s in (1, 2, 3)]),
                                                               pool.imap(clip, [(n, s) for n in CLIP for s in (1, 2, 3)]),
                                                               pool.imap(macro, [(n, s) for n in MACRO for s in (1, 2, 3)]),
                                                               pool.imap(script, [(n, s) for n in SCRIPT for s in (1, 2, 3)])):
            ok = not err and got is True and not bad and all(zero)
            print(("PASS " if ok else "FAIL ") + f"{name}, the first thing after a boot (noise {seed}): there, its memory zeroed, 40 frames, no "
                  "crash" + ("" if ok else f"  [{got} {zero} {bad[:3]} {err}]"), flush=True)
            fails += not ok
    print(f"\n{fails} failure(s)")
    sys.exit(1 if fails else 0)
