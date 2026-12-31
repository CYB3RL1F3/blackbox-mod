"""What src/xml/bigproj.c costs, in emulated instructions, card bytes and stack, against stock's own two calls put back
(bigrig.stock_sites), the disk task's step of one load each. Ceilings, with what was measured when written:
  a project that fits        9 instructions a byte of the file over stock's (6.9: the text's '<', '=' and '>' counted), 5 % of the load (4.3)
  a big one, in pieces       no more a byte than stock's whole read of a smaller one of the same kind + 10 % (2); the file read
                             at most three times over (looked at whole, looked through, its pieces), each time from the start on
  the watchdog's stamp       never further apart than 20 M instructions (9.9) while a big one loads (its limit is 10 s, 4,000 M cycles;
                             stock itself stamps nothing while it loads)
  the disk task's stack      within 200 bytes of stock's deepest (the same), and over 1,000 left (5,588)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_SP

import fwrig
from bigrig import Big, check, end, project, stock_sites, together
from test_bigproj_notes import seqs


def one(u, n, stock=False):
    x = project(u.base, seqs(n), 120)
    if stock:
        stock_sites(u)
    size, tot, stamps, reads = {}, [0], [0], [0]

    def block(uc, a, sz, d):
        k = size.get((a, sz))
        if k is None:
            c, k, i = uc.mem_read(a, sz), 0, 0
            while i < sz:
                i, k = i + (4 if c[i + 1] >= 0xE8 else 2), k + 1
            size[(a, sz)] = k
        tot[0] += k
    assert u.s.request_load(x)[0] and u.s.audio_block()
    tcb = next(t for h, t in ((h, u.r32(h)) for h in fwrig.THREAD_HANDLES) if u.r32(t + 0x30) < u.s.disk_sp <= u.r32(t + 0x30) + 0x4000)
    base = u.r32(tcb + 0x30)
    saved = u.uc.context_save()
    u.uc.context_restore(u.s.tasks["disk"]["ctx"])
    sp = u.uc.reg_read(UC_ARM_REG_SP)
    u.uc.context_restore(saved)
    u.uc.mem_write(base, b"\xa5" * (sp - base))
    u.uc.hook_add(UC_HOOK_BLOCK, block)
    u.uc.hook_add(UC_HOOK_CODE, lambda *a: stamps.append(tot[0]), begin=0x080469C4, end=0x080469C4)
    f_read = u.e.stubs[fwrig.F_READ]

    def read():
        reads[0] += u.e.arg(2)
        f_read()
    u.e.stubs[fwrig.F_READ] = read
    u.uc.ctl_flush_tb()
    assert u.s.disk_step(), u.s.b.crashes
    left = next(i for i, b in enumerate(bytes(u.uc.mem_read(base, sp - base))) if b != 0xA5)
    gap = max(b - a for a, b in zip(stamps, stamps[1:] + [tot[0]]))
    return dict(size=len(x), n=tot[0], pieces=len(u.pieces), answers=u.answers, gap=gap, reads=reads[0], left=left)


def main():
    u = Big()
    new, stock, big = together([(one, (u, 1024)), (one, (u, 1024, True)), (one, (u, 4096))])
    more = new["n"] - stock["n"]
    check(f"a project that fits ({new['size']:,} bytes): {new['n']:,} instructions, stock {stock['n']:,}: {more / new['size']:.1f} a byte more, {100 * more / stock['n']:.1f} %",
          new["pieces"] == 0 and new["answers"] == stock["answers"] == [1] and 0 <= more <= 9 * new["size"] and more <= .05 * stock["n"], (new, stock))
    check("... the same bytes off the card", new["reads"] == stock["reads"], (new["reads"], stock["reads"]))
    a, b = stock["n"] / stock["size"], big["n"] / big["size"]
    check(f"a big one ({big['size']:,} bytes, {big['pieces']} pieces): {big['n']:,}, {b:.0f} a byte, stock's {a:.0f} on the smaller", big["pieces"] > 3 and b <= 1.1 * a, big)
    check(f"... {big['reads'] / big['size']:.2f} times its bytes off the card", big["reads"] <= 3.4 * big["size"], big["reads"])
    check(f"... the watchdog's stamp every {big['gap']:,} instructions at the most", big["gap"] <= 20_000_000, big["gap"])
    check(f"the disk task's stack: {big['left']:,} bytes never used by the big one, {new['left']:,} by the small one, {stock['left']:,} by stock's",
          min(big["left"], new["left"]) >= max(1000, stock["left"] - 200), (big["left"], new["left"], stock["left"]))
    end()


if __name__ == "__main__":
    sys.exit(main())
