"""A project too big for the memory is read in pieces, src/bigproj.c (bank 2). Applied with `cave` (patches/cave.py).

Two calls inside stock's project loader FUN_08096ad8, so every way into it is covered (a project load, Pack, Clean):
  0x08096c86  bl FUN_080971cc, "read the whole file, parse it"           -> bp_open_b2
  0x08096fa4  bl FUN_08049f10(cell, "cell"), "the next one", in its loop  -> bp_next_b2
Both through rename_thunk.S's dispatcher rn_hook, which takes the address of a pair {stock, bank 2} in r12: without its
bank 2 the unit calls what it always called, with the same registers.

No bytes of the cave: the two stubs and the first pair stand in the loader's own dead code. After its loop stock looks up
document / session / activesequencelayer (0x0809701c..0x0809703b) and does nothing with it: three look-ups in the tree and
a cast, no store, r0-r3 only, all four written again before they are read (0x0809703c). Its three literals (0x08097074) are
used there alone: the second pair. test_bigproj.py proves both on the stock image."""
import os
import struct

from thumb import ROOT, bl, bw, symbols, word

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))
STOCK = open(os.path.join(ROOT, "firmware", "BLACKBOX-3.1.9.bin"), "rb").read()
READ, NEXT = 0x080971CC, 0x08049F10
AT_READ, AT_NEXT = 0x08096C86, 0x08096FA4
DEAD, DEAD_END, LITS = 0x0809701C, 0x0809703C, 0x08097074


def stock(at, n):
    return STOCK[at - 0x08040000:at - 0x08040000 + n]


def adr_r12(at, target):
    """adr.w r12, target (after `at`)"""
    d = target - ((at + 4) & ~3)
    assert 0 <= d < 0x100
    return struct.pack("<HH", 0xF20F, 0x0C00 | d)


def pair(old, new):
    return word(old | 1) + word(sym[new] | 1)


STUB_READ, STUB_NEXT, PAIR_READ = DEAD + 4, DEAD + 12, DEAD + 20
code = struct.pack("<HH", 0xE000 | (DEAD_END - DEAD - 4) >> 1, 0xBF00)       # b.n over it, nop
code += adr_r12(STUB_READ, PAIR_READ) + bw(STUB_READ + 4, sym["rn_hook"])
code += adr_r12(STUB_NEXT, LITS) + bw(STUB_NEXT + 4, sym["rn_hook"])
code += pair(READ, "bp_open_b2") + stock(DEAD + 28, 4)
assert len(code) == DEAD_END - DEAD

PATCHES = [
    (AT_READ, bl(AT_READ, READ), bl(AT_READ, STUB_READ)),
    (AT_NEXT, bl(AT_NEXT, NEXT), bl(AT_NEXT, STUB_NEXT)),
    (DEAD, stock(DEAD, DEAD_END - DEAD), code),
    (LITS, stock(LITS, 8), pair(NEXT, "bp_next_b2")),
]
