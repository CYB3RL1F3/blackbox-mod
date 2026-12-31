"""Sequencer: notes added or moved just ahead of the playhead play this pass (see seqfix.c). Apply with `cave`."""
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
    # the note REC recorded keeps stock's index, every other add gets the fix (seqfix.c seq_set): the recorder's
    # send (FUN_080a02c0 @0x080a074c) passes the cell's id as the post's word (r3; no stock caller does), so its note
    # alone arrives with the sequence's own id. In place, the same 3 instructions; the post FUN_0804c798 stays stock's:
    # `movs r3,#0; add r2,sp,#0x68; ldr r1,[sp,#0x18]` -> `ldr r1,[sp,#0x18]; add r2,sp,#0x68; mov r3,r1`
    (0x080A0744, bytes.fromhex("00231aaa0699"), bytes.fromhex("06991aaa0b46")),
]

# Sequence mode switch (src/seqs/seqmode.c): switching back across PADS restores the notes instead of clearing them
PATCHES += [
    (0x0809FEF6, bl(0x0809FEF6, 0x08098254), bl(0x0809FEF6, sym["seqmode_cross_thunk"])),
    (0x0809FF08, bl(0x0809FF08, 0x08063CC0), bl(0x0809FF08, sym["seqmode_clear"])),
] + [(at, bl(at, 0x0809ACEC), bl(at, sym["seqmode_forget"]))
     for at in (0x0809E178, 0x0809E1FA, 0x0809E25E, 0x0809E896, 0x0809E954)]   # preset load / new: forget it

# MOD sequences (src/stepmod/stepmod.h, src/seqs/seqfix.c, src/stepmod/stepmod.c; CYBERBOX): mode 3 of 0xb7
PATCHES += [
    # the send of a cell's settings to the engine (FUN_080985a0) reads the mode once: the MOD mask follows it
    (0x08098610, bl(0x08098610, 0x08093E9C), bl(0x08098610, sym["sm_mode"])),
    # ... and posts every layer-0 setting but EUCLID's 0x195 (src/seqs/euclid_thunk.S: the engine gets 2.5's messages)
    (0x080985F8, bl(0x080985F8, 0x0804C59C), bl(0x080985F8, sym["eu_post"])),
    # the mode switch (FUN_0809fa50, case 0xb7) clears + backs up when the CLASS changes (PADS / KEYS-MIDI / MOD:
    # (mode + 1) >> 1), not only across PADS: `clz r3,r0; lsrs r3,#5; clz r2,fp; lsrs r2,#5; cmp r3,r2` ->
    # `adds r0,#1; lsrs r0,#1; add.w r2,fp,#1; cmp.w r0,r2,lsr #1; nop` (the beq after it unchanged; same for 0..2)
    (0x0809FEC0, bytes.fromhex("b0fa80f35b09bbfa8bf252099342"),
     bytes.fromhex("013040080bf10102b0eb520f00bf")),
    # an empty sequence takes the mode of the first pad played on it (FUN_080a0932) unless it is MIDI: not MOD either
    # (`cmp r2,#2; beq` -> `bcs`)
    (0x080A0960, bytes.fromhex("33d0"), bytes.fromhex("33d2")),
    # live recording (FUN_080a02ce) never writes into a MOD sequence: its second read of the mode (same store, same
    # result as the first, still in r0) becomes `cmp r0,#3; beq skip`, then stock's test (mode != 0, or note == 0)
    (0x080A089E, bytes.fromhex("b7210398") + bl(0x080A08A2, 0x08093E9C) + bytes.fromhex("10b9bdf8603013bb"),
     bytes.fromhex("032828d020b9bdf8603023bb00bf00bf")),
]

# A change of Step Mode (FUN_0809fa50, case 0x88) uses the grid's UNDO copy as its scratch: seqfile.c step_set_b2
PATCHES += [(0x080A02AA, bl(0x080A02AA, 0x08098728), bl(0x080A02AA, sym["step_set"]))]

# Ratchets (ratchet.h): the <seqevent> reader's note branch keeps the "value2" it already parsed ([sp,#0x14]) as the
# note's +0x14 word (the hit count). Its two pre-zeroings of the lentks / lencount locals are dead (each is read only
# after the QueryInt that writes it returned 0) and become `ldr r3,[sp,#0x14]; str r3,[sp,#0x3c]`. Bank 1, so the word
# is kept on load and save with or without bank 2; only bank 2 plays it. (Before the clipboard's: test_seqclip.py
# wants those last.)
PATCHES += [(0x08095C58, bytes.fromhex("07900890"), bytes.fromhex("059b0f93"))]

# The Sequence Grid's clipboard (seqclip.c, seqclip_b2.c, CYBERBOX): cut / copy / paste a whole sequence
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
