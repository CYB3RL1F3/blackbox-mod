"""Stock's rectangle outline, line and doubled-glyph draws without a set-pixel call per pixel (src/pixels.c, bank 2).
Applied with `cave` (patches/cave.py pulls these in).

Every `bl` of FUN_0808e994 (outline), FUN_0808ea7e (line) and FUN_0808ed4c (a glyph at twice its size) in the image -
all of their callers: none is reached by a `b.w`, and no literal holds their addresses - goes to px_rect / px_line /
px_text (src/pixels_thunk.S), rename_thunk.S's shared dispatcher: with bank 2 live pixels.c, otherwise the stock function
itself, with the call's registers, stack and lr unchanged."""
import os

from thumb import ROOT, bl, symbols

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))
RECT, LINE, TEXT = 0x0808E994, 0x0808EA7E, 0x0808ED4C
RECT_SITES = (
    0x0808EBBE, 0x080A3BB6, 0x080A3BD6, 0x080A3C2C, 0x080A3C64, 0x080A3CBC, 0x080A3CFC, 0x080A44A6, 0x080A461E,
    0x080A463E, 0x080A475A, 0x080A477A, 0x080A47BA, 0x080A47DA, 0x080A4868, 0x080A4886, 0x080A48A6, 0x080A48C4,
    0x080A4936, 0x080A4956, 0x080AD74A, 0x080AD7CC, 0x080AEE54, 0x080B29D2, 0x080BCF04, 0x080BCF28, 0x080BCF5E,
    0x080BCF82, 0x080BD03E, 0x080BE672, 0x080BE6FA, 0x080BE722, 0x080BE746, 0x080BFB2A, 0x080BFB62, 0x080BFD98,
    0x080BFDBA, 0x080C215C, 0x080C4B86, 0x080C5A3E,
)
LINE_SITES = (
    0x0808EBDA, 0x0808EC22, 0x0808EC3A, 0x0808EC50, 0x0808ECC8, 0x0808ECD4, 0x080A451C, 0x080A455A, 0x080A458C,
    0x080A45C4, 0x080A465E, 0x080A467E, 0x080A9B26, 0x080AA22A, 0x080B2A12, 0x080B2A1E, 0x080B2A5C, 0x080B2A7C,
    0x080B2ABA, 0x080B2AF6, 0x080B2B16, 0x080B2B4C, 0x080C4A8C, 0x080C5AC4,
    0x080C620C, 0x080C623A, 0x080C6298, 0x080C62B0, 0x080C6596, 0x080C66CA, 0x080C670C, 0x080C6734, 0x080C6778,
    0x080C67AA, 0x080C67E4, 0x080C6810, 0x080C6854, 0x080C6924,
)
# (the piano roll draw's three line calls, 0x080BCB12 / 0x080BCBB8 / 0x080BCDF4, are patches/master.py's roll_line:
# stepmod.c writes those straight grid lines as spans, test_rollline.py)
TEXT_SITES = (0x0808EEBE,)   # FUN_0808ee54, the string draw, at twice the size

PATCHES = ([(at, bl(at, RECT), bl(at, sym["px_rect"])) for at in RECT_SITES]
           + [(at, bl(at, LINE), bl(at, sym["px_line"])) for at in LINE_SITES]
           + [(at, bl(at, TEXT), bl(at, sym["px_text"])) for at in TEXT_SITES])
