"""build.sh's placement step: b2place.list (the bank-2 functions that run most, and the place each wants in the instruction
cache) -> a piece of linker script that puts them first in bank 2, printed for out/b2place.ld (cave.ld INCLUDEs it).

    python3 src/b2/b2place.py objects     the objects build.sh compiles with a section per function
    python3 src/b2/b2place.py             after the compile: the linker script piece, and one line about it on stderr

A cache position is an address modulo 8 KB, in lines of 32 bytes (0..255). The LINKER leaves the gaps: before each function
it moves on to the next address with that position, so a function that grew or shrank changes the gaps and nothing else. This
file only picks the order that leaves little room unused, from the sizes of the moment. A function that is not there any more
(gone, renamed, inlined) is left out with a WARNING in the build's output, and test_b2place.py fails."""
import re
import subprocess
import sys

WAY = 0x2000                                       # one way of the core's cache: 256 lines of 32 bytes
START = 0x08100010                                 # bank 2 after its header (the ITCM image, if any, only moves the order's guess)


def entries(path="src/b2/b2place.list"):
    """[(object, function or *, line of the cache)]"""
    return [(o, f, int(n)) for o, f, n in (ln.split() for ln in open(path) if ln.strip() and not ln.startswith("#"))]


def one_piece(table):
    """objects with a `*` line: their code stays one section, as the compiler gives it"""
    return {o for o, f, _ in table if f == "*"}


def sections(obj):
    """{section: size} of an object's code"""
    out = subprocess.run(["arm-none-eabi-objdump", "-h", "-w", obj], capture_output=True, text=True, check=True).stdout
    return {m[1]: int(m[2], 16) for m in re.finditer(r"^\s*\d+ (\.text\S*)\s+([0-9a-f]+) ", out, re.M) if int(m[2], 16)}


def section_of(have, name):
    """a function's section: its own name's, or the biggest of the copies the compiler made of it (name.part.0, name.isra.0...)"""
    if ".text." + name in have:
        return ".text." + name
    own = [s for s in have if s.startswith(f".text.{name}.")]
    return max(own, key=lambda s: (have[s], s)) if own else None


def resolve(table, objdir="out/obj"):
    """-> [(object, section, size, address modulo 8 KB)], [what is missing]"""
    have, found, lost = {}, [], []
    itcm = {tuple(ln.split()) for ln in open("src/b2/itcm.list") if ln.strip() and not ln.startswith("#")}
    for o, f, n in table:
        if (o, f) in itcm:                         # it runs in ITCM (src/b2/itcm.list), past the cache
            continue
        try:
            have[o] = have.get(o) or sections(f"{objdir}/{o}.o")
        except subprocess.CalledProcessError:
            have[o] = {}
        s = ".text" if f == "*" else section_of(have[o], f)
        if s in have[o]:
            found.append((o, s, have[o][s], n * 32))
        else:
            lost.append(f"{o} {f}")
    return found, lost


def order(found):
    """always the one whose place comes next, from the best of the possible first ones -> (order, bytes unused)"""
    best = ([], 0)
    for first in range(len(found)):
        left, at, gap, out, x = list(found), START, 0, [], found[first]
        while left:
            left.remove(x)
            g = (x[3] - at) % WAY
            gap, at = gap + g, at + g + x[2]
            out.append(x)
            if left:
                x = min(left, key=lambda y: ((y[3] - at) % WAY, y))
        if not best[0] or gap < best[1]:
            best = (out, gap)
    return best


if __name__ == "__main__":
    TABLE = entries()
    if sys.argv[1:] == ["objects"]:
        print(" ".join(sorted({o for o, _, _ in TABLE} - one_piece(TABLE))))
        sys.exit(0)
    found, lost = resolve(TABLE)
    out, gap = order(found)
    for o, s, _, at in out:
        print(f"  . = ALIGN(ABSOLUTE(.) - {at:#x}, {WAY:#x}) + {at:#x}; out/obj/{o}.o({s})")
    print(f"b2place: {len(out)} functions at their place in the cache, {sum(x[2] for x in out):,} bytes, about {gap:,} left unused between them",
          file=sys.stderr)
    for x in lost:
        print(f"b2place: WARNING: b2place.list names {x}, which is not in this build: not placed (take the line out, or give the new name)",
              file=sys.stderr)
