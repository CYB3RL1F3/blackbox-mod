"""src/xml/bigproj.c's way in (patches/bigproj.py), and a project that fits: stock's own way.
  the stock image    the bytes the two stubs and the two pairs stand in are dead: every branch, load and pointer of the image is
                     decoded (test_deadcode.py's decoder); what reaches them is the block's own; the block stores nothing and
                     what it leaves in r0-r3 is written again before it is read; the loader's frame is the one bigproj.c takes
                     its answer's place in (the document at sp + 304, the answer at sp + 8, written once, read once)
  a project that fits   the read makes the same calls with the same arguments in the same order as FUN_080971cc's own, and every
                     byte the firmware holds after the load is the same as with stock's two calls put back; the word for the GUI
                     stays 0
  bank 2 erased      the same calls; the same project loads; one that does not fit ends where it always did, the allocator's `b .`
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs

import fwrig
from bigrig import HANG, SITES, Big, calls, cexpr, check, differs, end, lay, note, project, stock_sites, together

BASE, DEAD, LITS = 0x08040000, (0x0809701C, 0x0809703C), (0x08097074, 0x08097080)
STOCK, IMG = open(fwrig.STOCK, "rb").read(), open(fwrig.IMAGE, "rb").read()
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)


def code(lo, hi, img=STOCK):
    return [(i.address, i.mnemonic, i.op_str) for i in MD.disasm(img[lo - BASE:hi - BASE], lo)]


def image():
    g = {"__file__": __file__}
    exec(compile(open("tests/link/test_deadcode.py").read().split("# ---- stock: dead ----")[0], "test_deadcode_head", "exec"), g)
    into = lambda a: DEAD[0] <= a < DEAD[1] or LITS[0] <= a < LITS[1]  # noqa: E731
    tgt = g["targets"](STOCK, BASE)
    own = {a for a, _, _ in code(*DEAD)}
    outside = sorted({(a, t) for a, t in tgt if into(t) and a not in own})
    doors = {0x08096CE2, 0x08096CEE, 0x08096CFA, 0x08096D08}
    half = [(a, t) for a, t in outside if a not in doors]
    # a decode that starts in the middle of an instruction is none: every start 8 .. 40 bytes before steps over it
    real = [(hex(a), hex(t)) for a, t in half
            if sum(any(p == a for p, _, _ in code(a - k, a + 2)) for k in range(8, 42, 2)) > 8]
    check("stock: the block is entered at its first instruction only, by its loader's four branches (and from above)",
          {a for a, t in outside if a in doors} == doors and all(t == DEAD[0] for a, t in outside if a in doors), outside)
    check("stock: nothing else branches into it or loads from it or from its three literals", not real, real)
    ptr = [hex(a) for a, w in g["words"](STOCK, BASE) if into(w & ~1)]
    check("stock: no word points there", not ptr, ptr[:8])
    ops = code(*DEAD)
    check("stock: the block is three look-ups and a cast, no store",
          [m for _, m, _ in ops] == "ldr add bl cbz ldr bl cbz ldr bl cbz ldr ldr blx".split()
          and [o for _, m, o in ops if m == "bl"] == ["#0x8049ea4"] * 3, ops)
    check("stock: r0 and r1 are written before they are read after it, and a call comes before r2, r3 (r12)",
          [(m, o) for _, m, o in code(0x0809703C, 0x08097046)] == [("ldr", "r1, [sp]"), ("ldr", "r0, [sp, #0x12c]"), ("bl", "#0x80964f0"), ("b", "#0x8096c8e")],
          code(0x0809703C, 0x08097046))
    body = code(0x08096AD8, 0x08096DC8) + code(0x08096DEC, 0x0809704A)
    at8 = [(hex(a), m) for a, m, o in body if a > 0x08096C86 and re.search(r"\[sp, #8\]", o)]
    check("stock: the loader's frame: the document at sp + 304 in both calls, from the read on its answer at sp + 8 (one store, one load)",
          (0x08096C7E, "add", "r3, sp, #0x130") in body and (0x08096C8E, "add", "r0, sp, #0x130") in body
          and at8 == [("0x8096d14", "str"), ("0x809701a", "ldr")] and (0x08096C94, "mov", "r0, r5") in body, at8)
    new = code(DEAD[0], DEAD[0] + 20, IMG)
    word = lambda a: struct.unpack_from("<I", IMG, a - BASE)[0]  # noqa: E731
    check("this build: both calls go to the stubs, each hands rn_hook its pair, the first half of each pair is what stock called",
          [code(a, a + 4, IMG)[0][1:] for a in SITES] == [("bl", "#0x8097020"), ("bl", "#0x8097028")]
          and [m for _, m, _ in new] == ["b", "nop", "addw", "b.w", "addw", "b.w"] and new[0][2] == "#0x809703c"
          and (word(0x08097030), word(0x08097074)) == (0x080971CD, 0x08049F11), (new, hex(word(0x08097030)), hex(word(0x08097074))))


def notes(n):
    return [note(i % 16, 1 + i % 127, 0x100 | i % 16, vel=1 + i % 127, off=i // 16 * 50) for i in range(n)]


def one(u, how, xml):
    if how == "stock":
        stock_sites(u)
    try:
        log, got = calls(u, xml)
    except AssertionError:
        return "stopped", u.s.b.crashes, u.r32(HANG) & 0xFFFF
    u.step(40)
    j = u.s.call(u.S["j3_block"])[1]
    return log, got, u.ram(), u.r32(j + cexpr("J3_BIGP")), u.free()


def main():
    image()
    u, off = Big(), Big(b2live=False)
    fit = project(u.base, {(i // 4, i % 4): [lay({}, notes(12))] * 4 for i in range(16)}, 120)
    big = project(u.base, {(i // 4, i % 4): [lay({}, notes(40))] * 4 for i in range(16)}, 120)
    new, stock, gone, hang = together([(one, (u, "new", fit)), (one, (u, "stock", fit)), (one, (off, "new", fit)), (one, (off, "new", big))])
    check(f"a project that fits ({len(fit):,} bytes): the read's calls are stock's own, arguments and order ({len(stock[0])})",
          new[0] == stock[0] and [c[0] for c in new[0]] == ["memset", "f_open", "halloc"] + ["f_read", "memcpy"] * (len(fit) // 0xC400 + 1) + ["parse", "hfree", "f_close"]
          and new[1] == ([1], 0), (new[0], stock[0], new[1]))
    check("... and every byte the firmware holds after it, the GUI's word 0", differs(new[2], stock[2]) == [] and new[3] == 0 and new[4] == stock[4],
          (differs(new[2], stock[2])[:9], new[3]))
    check("bank 2 erased: the same calls, loaded", [c[0] for c in gone[0]] == [c[0] for c in stock[0]] and gone[1][0] == [1], (gone[0], gone[1]))
    check(f"bank 2 erased: a project that does not fit ({len(big):,} bytes) ends as it always did",
          hang[0] == "stopped" and "0x0808A37C" in str(hang[1]), hang)
    end()


if __name__ == "__main__":
    main()
