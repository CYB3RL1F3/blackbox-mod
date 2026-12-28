"""Every door to the .clip / .seq state, on a unit whose RAM holds noise at power-on (fwrig.py: Boot.power_on), as the real one's
does. Stock's permanent allocator FUN_0804436c clears nothing; the first test build of 2.8 read zeros into its new block and
crashed at 0x080aec62 (saveload_ui.c box_off, a widget's parent that was noise) at each of these, each the first thing done
after a boot: INFO on an empty pad (its Record page takes the state for CLIP's button), LOAD on the Sequence Grid, SAVE and LOAD of
a pad's Mode list, SAVE of a sequence. Three different noises.
Checked: the screen each one opens, 40 frames after it with nothing crashed and no wild read; the state zero when it is handed out
but for what its own code has written since (sl_perm's return, looked at there); the holding patterns' block too.
"""
import multiprocessing
import os
import sys

import fwrig

APP, GUI_PTR = fwrig.APP, 0x24002E6C
SCR_RECORD, SCR_BROWSER, SCR_KB, SCR_GRID = 4, 8, 0x10, 0x2C


def door(job):
    name, seed = job
    os.environ["FW_NOISE"] = str(seed)
    src = open("test_emptypad.py").read()
    ns = {"__name__": "rig", "__file__": os.path.abspath("test_emptypad.py")}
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
        else:
            u.screen_to(SCR_GRID)
            u.tcall(e.sym["slu_save"], view(), 1, 0x100)
        u.steps(40)
        if name == "SAVE of a sequence" and "sf_snap" in e.sym:      # Enter: the holding patterns
            u.tcall(e.sym["sf_snap"], 0x100)
            u.steps(4)
        return name, seed, u.screen(), taken, u.s.b.crashes + u.s.b.wild, ""
    except Exception as ex:
        return name, seed, None, [], [], f"{type(ex).__name__} {ex}"[:300]


WANT = {"INFO on an empty pad": SCR_RECORD, "LOAD on the Sequence Grid": SCR_BROWSER, "SAVE of a pad": SCR_KB,
        "LOAD of a pad": SCR_BROWSER, "SAVE of a sequence": SCR_KB}
if __name__ == "__main__":
    fails = 0
    with multiprocessing.get_context("spawn").Pool(3) as pool:
        for name, seed, screen, taken, bad, err in pool.imap(door, [(n, s) for n in WANT for s in (1, 2, 3)]):
            blocks = 2 if name == "SAVE of a sequence" else 1
            ok = not err and screen == WANT[name] and not bad and len(taken) == blocks and all(z for _, z in taken)
            print(("PASS " if ok else "FAIL ") + f"{name}, the first thing after a boot (noise {seed}): screen {WANT[name]:#x}, its "
                  f"memory zeroed ({blocks} block{'s' if blocks > 1 else ''}), 40 frames, no crash"
                  + ("" if ok else f"  [{screen} {taken} {bad[:3]} {err}]"), flush=True)
            fails += not ok
    print(f"\n{fails} failure(s)")
    sys.exit(1 if fails else 0)
