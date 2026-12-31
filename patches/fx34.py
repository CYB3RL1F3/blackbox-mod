"""FX3 (crusher) and FX4 (flanger), src/fx/fx34.c (bank 2). Applied with `cave` (patches/cave.py pulls these in).

The project loader's FUN_08095910 runs a <cell>'s "type and defaults" (FUN_08093f20) before it reads the cell's
<params>, and it reads only the settings the store then holds. For FX cell rows 3 and 4 (the writer gives them
type="null") that call goes to fx34_type (rename_thunk.S's dispatcher), which runs it and then puts FX3's / FX4's
settings at their defaults into the store, so the preset's values are read into them. Without bank 2 the stub goes
straight to FUN_08093f20. The audio side (meter.c's thunk, fxout.c fxret_mix) and the knob list (munchi.cpp
munchi_list) are changed in their own sources."""
import os

from thumb import ROOT, bl, symbols

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))
TYPE_DEFAULTS = 0x08093F20
SITE = 0x08095986   # FUN_08095910: bl FUN_08093f20 (r0 = the cell, r1 = its type's record)

PATCHES = [(SITE, bl(SITE, TYPE_DEFAULTS), bl(SITE, sym["fx34_type"]))]
