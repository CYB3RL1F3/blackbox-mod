"""Sequencer: notes added or moved just ahead of the playhead play this pass (see src/seqfix.c). Apply with `cave`."""
import os

from thumb import ROOT, bl, symbols, word

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))

NOTE_SEQ_VTABLE = 0x080D0744

PATCHES = [
    # note-seq methods: add / update (+0x58) and delete (+0x5c)
    (NOTE_SEQ_VTABLE + 0x58, word(0x0805C0D9), word(sym["seq_set"] | 1)),
    (NOTE_SEQ_VTABLE + 0x5C, word(0x0805C0F1), word(sym["seq_del"] | 1)),
    # the one call to the player: record "now" per sequence on the way in
    (0x0805D9A4, bl(0x0805D9A4, 0x0805D1D8), bl(0x0805D9A4, sym["seq_play"])),
]

# Sequence mode switch (src/seqmode.c): switching back across PADS restores the notes instead of clearing them
PATCHES += [
    (0x0809FEF6, bl(0x0809FEF6, 0x08098254), bl(0x0809FEF6, sym["seqmode_cross_thunk"])),
    (0x0809FF08, bl(0x0809FF08, 0x08063CC0), bl(0x0809FF08, sym["seqmode_clear"])),
] + [(at, bl(at, 0x0809ACEC), bl(at, sym["seqmode_forget"]))
     for at in (0x0809E178, 0x0809E1FA, 0x0809E25E, 0x0809E896, 0x0809E954)]   # preset load / new: forget it

# The Sequence Grid's clipboard (src/seqclip.c, src/seqclip_b2.c, CYBERBOX): cut / copy / paste a whole sequence
PATCHES += [
    # the lower-right knob's turn (FUN_080b0b74 on its stepper, view + 0x1ae0): 3 positions (the third: CUT / COPY /
    # PSTE / CLR) only while the clipboard is there, else stock's 2 (the grid ctor's count at 0x080B5256 stays stock's)
    (0x080B5528, bl(0x080B5528, 0x080B0B74), bl(0x080B5528, sym["sc_knob"])),
    # the knob's page store `add.w r2,r5,#0x1000; strb.w r3,[r2,#0xaf8]` -> `mov r0,r5; bl sc_panels; mov r3,r0`:
    # stock's show / hide right after runs on what sc_panels returns (0 = the button panel, else A-D)
    (0x080B5540, bytes.fromhex("05f5805282f8f83a"), bytes.fromhex("2846") + bl(0x080B5542, sym["sc_panels"]) + bytes.fromhex("0346")),
    # the grid's child notify (vtable 0x080f0e90 + 0x30): the panel's buttons and the select-only tap
    (0x080F0EC0, word(0x080B4DED), word(sym["sc_child"] | 1)),
    # a selection's reset of the knob stepper (bl 0x080b074c inside FUN_080b4c80): stock's, but skipped while the
    # clipboard page is shown, so a tap there leaves the knob on that page
    (0x080B4D2E, bl(0x080B4D2E, 0x080B074C), bl(0x080B4D2E, sym["sc_reset"])),
]

