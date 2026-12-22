"""The FX screen's page order and the FX sends' modulation (src/fxsend.c, bank 2; the stubs in src/rename_thunk.S).
Applied with `cave` (patches/cave.py pulls these in), so the build command and the image's name do not change.
Without bank 2 each stub goes straight to the stock function it replaces."""
import os

from thumb import ROOT, bl, symbols

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))
SET_SCREEN, SEND_MIX = 0x0809EAEC, 0x0804DB4C
FX_BUTTON = (0x080A32B2, 0x080A32BE, 0x080A32CA)              # FUN_080a2e60, button 4: set_screen 0x37 / 0x30 / 0x36
SEND_SITES = (0x0805AA2A, 0x0805AA42, 0x08068BB0, 0x08068C04)  # Sample / Multi FX 2, FX 1; Clip / Slicer FX 2, FX 1

PATCHES = ([(at, bl(at, SET_SCREEN), bl(at, sym["fx_order"])) for at in FX_BUTTON]
           + [(at, bl(at, SEND_MIX), bl(at, sym["fx_send"])) for at in SEND_SITES])
