"""Save / Save As / Pack write preset.xml by streaming (src/xml/savexml.c) instead of through stock's document build.

Stock's five calls to the preset writer FUN_08096754 (all in the disk task, under the file-command dispatcher
FUN_08092f5c) go to savexml, which takes the same arguments and returns what stock would. Applied with `cave`
(patches/cave.py pulls these in), so the build command does not change."""
import os

from thumb import ROOT, bl, symbols

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))

WRITER = 0x08096754
SITES = (
    0x08091968,   # FUN_080918c8: a preset that loaded from its fallback file is written back as preset.xml
    0x080921F2,   # FUN_08091e80: Save / Save As (one branch)
    0x08092290,   # FUN_08091e80: Save / Save As (the other)
    0x08092750,   # FUN_080922e4: Pack
    0x08092E14,   # FUN_08092c58: file command 0x15
)

# the loader's two <modsource> readers: a source's name -> its code through seqpage.c's (SEQ's "seq<N>g<G>"; rename_thunk.S,
# stock's own without bank 2)
SRC_CODE, SRC_CODE_SITES = 0x0808E3F4, (0x08095B9A, 0x0809632C)

# The MOD page (FUN_080b7878 @0x080b797e) and the knob page (@0x080b67b2) match a slot's code in the Source table after
# turning every code from 0x8000 up into 0x8000 (MIDI CC: 0x8000 | ch << 7 | cc, at most 0x87ff). In place, the same
# 10 bytes: every code from 0x4000 up loses its low 14 bits, so a SEQ code (0x4000 | glide << 5 | seq) is SEQ's 0x4000
# and a CC code still 0x8000; a code below 0x4000 is matched as before.
#   cmp.w rX, #0x8000; it hs; movhs.w rX, #0x8000  ->  cmp.w rX, #0x4000; it hs; bfchs rX, #0, #14
NORMALISE = (
    (0x080B797E, bytes.fromhex("b8f5004f28bf4ff40048"), bytes.fromhex("b8f5804f28bf6ff30d08")),   # r8
    (0x080B67B2, bytes.fromhex("b0f5004f28bf4ff40040"), bytes.fromhex("b0f5804f28bf6ff30d00")),   # r0
)

PATCHES = ([(at, bl(at, WRITER), bl(at, sym["savexml"])) for at in SITES]
           + [(at, bl(at, SRC_CODE), bl(at, sym["sx_src_code"])) for at in SRC_CODE_SITES]
           + list(NORMALISE))
