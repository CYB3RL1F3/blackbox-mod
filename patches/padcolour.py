"""Pad and sequence colours and names (src/padcolour.c, src/name.c). Applied with `cave` (patches/cave.py pulls these in),
so the build command does not change.

The ids: Color 0x181 on pads and sequences, the name's three words 0x185 / 0x187 / 0x18a (no page shows those)."""
import os
import struct

from thumb import ROOT, bl, bw, symbols, word

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))
COLOR = struct.pack("<H", 0x181)
# bl FUN_0809ad74 (a cell's info: a pad's sample name) where it is shown, besides the Pads screen's 0x080b3f3e
NAME_SITES = (0x080ABB8A, 0x080B5B88, 0x080AB992, 0x080A72D8, 0x080B6762, 0x080A8102, 0x080ACC8A)
# the Waveform screen's header (FUN_080a54a0): its four label copies (bl strncpy FUN_080c8b86, 12 / 9 characters); its
# cell info call (0x080a5526) stays stock's: that text is what it compares to see a new sample
WAVE_SITES = (0x080A557C, 0x080A559A, 0x080A566C, 0x080A568A)


def hook(at, stock, name):
    return (at, bl(at, stock), bl(at, sym[name]))


PATCHES = [
    # the shared pad-cell draw FUN_080a43b8: its idle (colour 1) and selected (colour 4) fills; padcol_fill keeps every
    # cell that is not a Pads or Sequence Grid cell stock (Mixer, the FX grid, the layer grid, EXT)
    hook(0x080A444C, 0x0808EA22, "padcol_fill"),
    hook(0x080A4440, 0x0808EA22, "padcol_fill"),
    # the Pads tick's per-pad status setter: a coloured pad redrawn whole when it starts / stops playing
    hook(0x080B47D0, 0x080A4F38, "padcol_status"),
    # the Sequence Grid's empty-step dots (r4 = the overlay: src/padcol_thunk.S)
    hook(0x080C196E, 0x0808EA22, "padcol_dot_thunk"),
    # a sequence's defaults (cell type 0x47), last add "0x7a = 0": Color and the name follow it
    hook(0x08094426, 0x08093EF6, "seq_defaults"),
    # "Color:" in the first free slot of each pad Conf page (page 4), both copies of the tables, every pad mode
    # (filter.py fills the slots before these on Sample / Multisample / Clip / Slicer)
    *[(at, b"\0\0", COLOR) for at in (0x080EFD50, 0x080EFBE6, 0x080EFA7E, 0x080EF916, 0x080EF640,       # copy 1
                                      0x080EF4E0, 0x080EF376, 0x080EF20E, 0x080EF0A0)],                # copy 2
    # ... and on the Seq tab (layer 1, page 0) after Duty Cycle, Quant Size, Step Mode, MIDI Out: DispMode PADS / KEYS,
    # then MIDI (FUN_080996b0 copies a page's ids into a struct with room for 9: 5 is safe)
    (0x080EEF30, b"\0\0", COLOR),
    (0x080EEEE8, b"\0\0", COLOR),
    # ... and that Color is the sequence's, in layer 0, whichever pattern is current (src/seqlayer_thunk.S, in DEAD2):
    # the get's and the set's read of the current pattern (setting 0xc0) answers 0 for Color, stock's value otherwise
    hook(0x08099654, 0x08093E9C, "seq_layer_get"),
    hook(0x0809FE48, 0x08093E9C, "seq_layer_set"),
    # Rename: stock's naming keyboard's notify, the pad editing view's header and notify, the Pads screen's cell name,
    # the status bar's two sequence titles, the Sequence Grid's step-dot overlay draw. Each goes to a bank 1 stub
    # (src/rename_thunk.S): the names' code (src/rename.c, bank 2) with bank 2 live, the stock call replaced here otherwise
    (0x080F1814, word(0x080C4305), word(sym["rn_kb_notify"] | 1)),
    hook(0x080B89FE, 0x080A3DEC, "pn_header"),
    (0x080F12B4, word(0x080B9405), word(sym["pn_notify"] | 1)),
    hook(0x080B3F3E, 0x0809AD74, "pad_info"),
    # ... and every other screen that shows a pad's sample name through the same cell info, to the same stub: the FX
    # grid's and the Mixer's cells and the headers of the pad's other screens (GUI + 0x36910, 0x2a040, 0x1b640,
    # 0x164a0, 0x41150). The other callers use only its flags, or (the Waveform screen) its text to see a new sample,
    # and keep stock's call; the Waveform screen's header labels take the name at their copies instead
    *[hook(at, 0x0809AD74, "pad_info") for at in NAME_SITES],
    *[hook(at, 0x080C8B86, "wave_name") for at in WAVE_SITES],
    hook(0x0809C0DA, 0x080C89F4, "seq_title"),
    hook(0x0809C0CA, 0x080C89F4, "seq_title_roll"),
    (0x080F169C, word(0x080C18F3), word(sym["seqov_draw"] | 1)),
    # The empty pad's screen (src/emptypad.c, bank 2 live only: rename_thunk.S): the Record view's notify and message
    # handler (its Osc / Wavetable buttons), and the four "no file" tests that open it for an Oscillator / Wavetable pad
    (0x080F1588, word(0x080BEEB9), word(sym["rec_notify"] | 1)),
    (0x080F158C, word(0x080BF175), word(sym["rec_msg"] | 1)),
    *[hook(at, 0x08046070, "pad_empty") for at in (0x0809F320, 0x0809FA0C, 0x080A3006, 0x080A316C)],
    # Wavetable (src/wavetable.c): voice start's sample lookup - a Wavetable pad's voice gets the fake source
    hook(0x080588CA, 0x08055054, "wt_find"),
    # ... and the permanent SDRAM allocator's crash branch (FUN_0804436c: `ldr r0, =msg` + the first half of `bl print`,
    # whose message print is an empty stub): the Wavetable's heap blocks go back, then it returns or hangs as it did
    # (src/wavetable_thunk.S jumps to the `bl 0x0808a37c` at 0x08044396, which stays)
    (0x08044390, bytes.fromhex("0448fff7"), bw(0x08044390, sym["perm_rescue_thunk"])),
    # a rect fill on an orientation 1 surface (FUN_0808f920 -> FUN_08041c68): small L8 rects on the CPU (src/dfill.c)
    hook(0x0808F95E, 0x08041C68, "dfill"),
]
