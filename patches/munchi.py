"""Munchi Delay in the delay slot: Type Delay / Munchi (see src/munchi/munchi.cpp). Apply together with `cave`."""
import os

from thumb import ROOT, bl, symbols, word

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))


def hook(at, stock, name):
    return (at, bl(at, stock), bl(at, sym[name]))


PATCHES = [
    hook(0x0808DE8E, 0x0808C0D8, "munchi_register"),        # param 0x197 'FX1:' -> "Type:" Delay/Munchi + 3 settings
    hook(0x0809444A, 0x08093EF6, "munchi_defaults_first"),  # delay cell defaults: Type first
    hook(0x08094494, 0x08093EF6, "munchi_defaults_last"),   # ... Wand / Random / Freeze last
    hook(0x08054F3A, 0x080548C8, "munchi_process"),         # delay vtable wrapper: the process call
    hook(0x08098E72, 0x080A50FC, "munchi_list"),            # settings-list fill: per-Type controls on the FX pages
    hook(0x0808BA8A, 0x080AB880, "fxout_open"),             # knob screen opened (GUI msg 0x9d): the knobs, not FX OUT
    # the engine's "Out 1 += effect return" (3.3.x): the FX OUT page's Output picks the bus (fxret_thunk.S, fxout.c)
    (0x08053506, bl(0x08053506, 0x0804DA6C), bl(0x08053506, sym["fxret_dly_thunk"])),
    (0x08053516, bl(0x08053516, 0x0804DA6C), bl(0x08053516, sym["fxret_rev_thunk"])),
    # FX knob screen vtable +0x10 (message handler): rebuild the page after a Type change
    (0x080F07F0, word(0x080AB901), word(sym["fx_screen_msg"] | 1)),
    # ... and its +0x30 (what its children send up): a tap on the OUT tab flips to the FX OUT page (fxout.c)
    (0x080F07EC, word(0x080AB9B5), word(sym["fx_screen_child"] | 1)),
    # 2.6: stock's delay-line gliding read (FUN_0806ab70, the loop at 0x0806abdc..0x0806ac2e; the delay's lines and stock
    # object 0x3b's) rewritten in place. Per sample the same loads and the same float operations (stock's own vadd, vcvt,
    # vsub, vfms, vsub) on the same operands; the read index is kept as a pointer into the line: (index + step) % size by
    # compare-and-subtract, (index + 1) % size by a conditional load (the line's first word at its last), the frame count
    # counted down, and the index rebuilt from the pointer for stock's own store at 0x0806ac2e. No divide is left, and it
    # runs fewer instructions than stock (19 a sample against 20; 2,440 against 2,564 for a 128-frame block). Exact because
    # the only writers of +8 / +0xc, the line functions (0x0806aa6c .. 0x0806ab70) and src/munchi/munchi.cpp's clear_chunk (both
    # set to 0), keep index < size (>= 256) and the fraction in [0, 1),
    # and the step is the rate clamped to [0.5, 2] plus that fraction: at most 2. test_glide.py runs both on random lines.
    (0x0806ABDC, bytes.fromhex("b446206806eb850561695a1c00eb830775ee065ad7ed007ab2fbf1f601fb1622bdeee57a00eb820217ee106ab8"
                               "eec77ad2ed006a334477eee66ab3fbf1f6e6eec67a01fb163335eec76aecec017aac45dbd1"),
     bytes.fromhex("2068616900eb830789004218a2f10402d7ed007a97420cbfd0ed006ad7ed016a75ee065abdeee57a77eee66a"
                   "17ee10cab8eec77ae6eec67a07eb8c0735eec76a974288bf7f1ae6ec017a013de0d13b1a9b08")),
]
