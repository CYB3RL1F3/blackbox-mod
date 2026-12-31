"""Pad crunch (Interp list) + 24 dB state-variable filter with resonance drive in place of the stock biquad (see filter.c). Apply with `cave`."""
import os
import struct

from thumb import ROOT, bl, symbols, word

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))


def hook(at, stock, name):
    return (at, bl(at, stock), bl(at, sym[name]))


PATCHES = [
    # parameter registration: Interp list 2 -> 9 entries
    hook(0x0808D92A, 0x0808C0D8, "interp_register"),
    # per-voice filter process: sample pads, clip / slicer voices
    hook(0x08055C60, 0x080762D8, "filter_voice_a"),
    hook(0x080669D6, 0x080762D8, "filter_voice_b"),
    # machine modes: note the rate in the voice, park pad / position / rate on the way into the sample-voice reader,
    # then swap its two kernels
    hook(0x08057214, 0x08055F0C, "voice_read_a"),
    hook(0x080574CE, 0x08055F0C, "voice_read_a"),
    hook(0x080575D2, 0x08055F0C, "voice_read_a"),
    hook(0x08057694, 0x08055F0C, "voice_read_a"),
    # granular voices (CYBERBOX 2.8, src/grain/gran_thunk.S): the grain renderer, one grain's block, at its one call
    hook(0x08058086, 0x08057DB8, "gran_grain"),
    # clip / slicer voices: their own reader, replaced for the machine modes (3.1.U)
    hook(0x08066622, 0x080662E4, "clip_read_b"),
    # the six kernel calls in the sample-voice reader: a machine's reader, or stock's kernel, or for a stereo voice
    # both channels at its left call (pitch_dsp.c)
    hook(0x0805619A, 0x080619D0, "read_kernel"),
    hook(0x080561BE, 0x080619D0, "read_kernel"),
    hook(0x080561D4, 0x080619D0, "read_kernel"),
    hook(0x08056010, 0x08061A64, "read_kernel"),
    hook(0x08056098, 0x08061A64, "read_kernel"),
    hook(0x080560BC, 0x08061A64, "read_kernel"),
    # pad-mode parameter pages (FUN_08098d40, 5 pages x 36 ids per mode), page 4 = the pad page: Interp right under
    # Saturation (0xdb) on Sample, Multisample, Slicer and Clip (stock had it only on Sample / Multisample, further down),
    # and under it Insert (0x1b6) and Input (0x1c7, src/insert/insert.c: the pad's insert effect and the live input
    # played through it); each list grows into its next empty slot(s)
    (0x080EFD38, struct.pack("<12H", 0xDB, 0x93, 0x95, 0x62, 0xA0, 0xC4, 0xF1, 0x6A, 0xD0, 0xF5, 0, 0),
     struct.pack("<12H", 0xDB, 0xF1, 0x1B6, 0x1C7, 0x93, 0x95, 0x62, 0xA0, 0xC4, 0x6A, 0xD0, 0xF5)),      # Sample
    (0x080EFBD0, struct.pack("<11H", 0xDB, 0x93, 0x95, 0x62, 0xA0, 0xF5, 0xC4, 0xF1, 0x6A, 0, 0),
     struct.pack("<11H", 0xDB, 0xF1, 0x1B6, 0x1C7, 0x93, 0x95, 0x62, 0xA0, 0xF5, 0xC4, 0x6A)),            # Multisample
    (0x080EF900, struct.pack("<11H", 0xDB, 0x93, 0x95, 0x62, 0xC4, 0xA1, 0x6A, 0xF5, 0, 0, 0),
     struct.pack("<11H", 0xDB, 0xF1, 0x1B6, 0x1C7, 0x93, 0x95, 0x62, 0xC4, 0xA1, 0x6A, 0xF5)),            # Slicer
    (0x080EFA68, struct.pack("<11H", 0xDB, 0x93, 0x95, 0x62, 0xC4, 0xA1, 0x6A, 0xF5, 0, 0, 0),
     struct.pack("<11H", 0xDB, 0xF1, 0x1B6, 0x1C7, 0x93, 0x95, 0x62, 0xC4, 0xA1, 0x6A, 0xF5)),            # Clip
    # the same three pages in the second copy of the tables (pad cells of class type 0x4c, FUN_08098d40)
    (0x080EF4C8, struct.pack("<12H", 0xDB, 0x93, 0x95, 0x62, 0xA0, 0xC4, 0xF1, 0x6A, 0xD0, 0xF5, 0, 0),
     struct.pack("<12H", 0xDB, 0xF1, 0x1B6, 0x1C7, 0x93, 0x95, 0x62, 0xA0, 0xC4, 0x6A, 0xD0, 0xF5)),      # Sample
    (0x080EF1F8, struct.pack("<11H", 0xDB, 0x93, 0x95, 0x62, 0xC4, 0xA0, 0x6A, 0xF5, 0, 0, 0),
     struct.pack("<11H", 0xDB, 0xF1, 0x1B6, 0x1C7, 0x93, 0x95, 0x62, 0xC4, 0xA0, 0x6A, 0xF5)),            # Slicer
    (0x080EF360, struct.pack("<11H", 0xDB, 0x93, 0x95, 0x62, 0xC4, 0xA1, 0x6A, 0xF5, 0, 0, 0),
     struct.pack("<11H", 0xDB, 0xF1, 0x1B6, 0x1C7, 0x93, 0x95, 0x62, 0xC4, 0xA1, 0x6A, 0xF5)),            # Clip
    # Granular pads, both copies (2.12): Insert and Input at the same place, under Saturation (stock gives them no Interp);
    # Color goes on after them (patches/padcolour.py). The engine is a Sample pad's: insert.c's hooks are in their pad process
    *[(at, struct.pack("<10H", 0xDB, 0x93, 0x95, 0x62, 0xC4, 0x6A, 0xD0, 0xF5, 0, 0),
       struct.pack("<10H", 0xDB, 0x1B6, 0x1C7, 0x93, 0x95, 0x62, 0xC4, 0x6A, 0xD0, 0xF5)) for at in (0x080EF630, 0x080EF090)],
    # Clip pads, page 1 (POS): "Stretch:" (0x14c, src/stretch/stretch.c) under Sync, in both copies of the tables
    (0x080EF990, struct.pack("<5H", 0x8D, 0xD2, 0x47, 0x94, 0), struct.pack("<5H", 0x8D, 0xD2, 0x47, 0x94, 0x14C)),
    (0x080EF288, struct.pack("<5H", 0x8D, 0xD2, 0x47, 0x94, 0), struct.pack("<5H", 0x8D, 0xD2, 0x47, 0x94, 0x14C)),
    # Slicer pads, page 1 (POS): "Stretch:" in its free last slot, both copies (research/slicer/SLICER_PLAYBACK_RE.md 4.2)
    (0x080EF828, struct.pack("<8H", 0x8D, 0xF2, 0xD2, 0xF3, 0xF4, 0x4E, 0xA2, 0), struct.pack("<8H", 0x8D, 0xF2, 0xD2, 0xF3, 0xF4, 0x4E, 0xA2, 0x14C)),
    (0x080EF120, struct.pack("<8H", 0x8D, 0xF2, 0xD2, 0xF3, 0xF4, 0x4E, 0xA2, 0), struct.pack("<8H", 0x8D, 0xF2, 0xD2, 0xF3, 0xF4, 0x4E, 0xA2, 0x14C)),
    # the marker spawn (Slicer Sync on, Clip Sync = Slice): stretch.c mk_spawn records each slice for the models
    hook(0x080655E6, 0x08065290, "mk_spawn"),
    # every spawn of a clip / slicer segment (FUN_08065290, and FUN_08065550's inline copy) clears its +0x3c flag with
    # a byte store of a zero register: a word store instead also clears +0x3d..+0x3f, three bytes stock never reads or
    # writes. stretch_dsp.c (a Slicer slice's Direction) marks a note's first read in +0x3f (stretch.h SEG_MARK)
    (0x08065318, bytes.fromhex("82f86cc0"), bytes.fromhex("c2f86cc0")),   # strb.w ip, [r2, #108] -> str.w (ip = 0)
    (0x080656D4, bytes.fromhex("81f86c30"), bytes.fromhex("c1f86c30")),   # strb.w r3, [r1, #108] -> str.w (r3 = 0)
    # a Loop None note's end (FUN_08056f0c, 2.11: revmod.c turns a note while it sounds): which end it is comes from the way
    # the note goes (voice + 0x24, 1 = forwards), not from its pad's Reverse (pad + 0x10c). A note keeps the way its pad's
    # Reverse gave it at its start, so the two say the same (each the other's opposite: the branches are turned round) unless
    # Reverse was changed meanwhile: that note was cut there, and now plays on. Same instruction count. Also without bank 2
    (0x08056F48, bytes.fromhex("96f80c11"), bytes.fromhex("95f82410")),   # ldrb.w r1, [r6, #268] -> [r5, #36]
    (0x08056F4E, bytes.fromhex("e9b9"), bytes.fromhex("e9b1")),           # cbnz r1 -> cbz r1
    (0x08056F62, bytes.fromhex("96f80c31"), bytes.fromhex("95f82430")),   # ldrb.w r3, [r6, #268] -> [r5, #36]
    (0x08056F6A, bytes.fromhex("1bbb"), bytes.fromhex("1bb3")),           # cbnz r3 -> cbz r3
    (0x08056F80, bytes.fromhex("96f80c11"), bytes.fromhex("95f82410")),   # ldrb.w r1, [r6, #268] -> [r5, #36]
    (0x08056F8A, bytes.fromhex("e1d0"), bytes.fromhex("e1d1")),           # beq -> bne
]

# A pitched stereo Clip / Slicer segment (2.10): the reader FUN_080662e4 ran its kernel FUN_080603ec twice, the left channel
# (@0x080663ec) then the right (@0x08066404). In place, in those calls' own 62 bytes (0x080663cc..0x0806640a, nothing jumps
# into them), no byte of the cave:
#   bl b2_live; cbz r0, 1f; vmov s0, s16; mov r0, sp; mov r1, r6; ldr r3, =clip_pair_b2; blx r3; b 0x08066390
#                                                                 both in one pass, off this frame: resample_b2.c
#   1: ldr r3, [sp, #80]; ldr r3, [r3]; str r3, [sp, #36]; ldr r2, [sp, #24]; ldr r4, [sp, #72]; strd r2, r4, [sp]
#   vmov s0, s16; ldr r0, [sp, #16]; mov r1, r6; add r2, sp, #32; add r3, sp, #36; bl 0x080603ec    stock's left call
#   ldr r5, [sp, #28]; ldr r4, [sp, #20]; b 0x0806637a          the right: the one-channel path's call, the same arguments
# (the left call's count of samples used, [sp, #32], is no longer set first: the kernel writes it and never reads it).
# test_resample.py runs both halves against stock's bytes.
_stock = open(os.path.join(ROOT, "firmware", "BLACKBOX-3.1.9.bin"), "rb").read()
PATCHES.append((0x080663CC, _stock[0x080663CC - 0x08040000:0x0806640A - 0x08040000],
                bl(0x080663CC, sym["b2_live"])
                + bytes.fromhex("30b1b0ee480a684631460a4b9847d7e7149b1b680993069a129ccde90024b0ee480a0498314608aa09abf9f7f7ff"
                                "079d059cbae7") + word(sym["clip_pair_b2"] | 1) + bytes.fromhex("00bf")))
