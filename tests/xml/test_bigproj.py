"""A project read in pieces (bigproj.c) ends as stock's whole read does. The whole firmware (bigrig.py, fwrig.Sim),
its RAM noise at power-on. Files that fit are loaded twice from one booted state: as they come, and with the reader told
that nothing is free (its first look) and that only so much is (the others): every piece then ends somewhere else. Compared:
every byte of RAM the firmware holds (DTCM, the SRAMs, the backup SRAM, the SDRAM's permanent and heap side; free memory and
what is below a task's stack pointer are not), 200 blocks of sound with 12 sequences on, the file the project is saved as,
what is free.
  whole     a project with something of everything (bigrig.rich): every setting anywhere in its range, the mod's own among
            them (names, colours, Wavetable, Oscillator, Chopper, Stretch, slice directions, the pad filter and delay, FX3 /
            FX4 and their sends), slices, modulation sources of every kind, sequences of the four kinds with conditions,
            ratchets, names and EUCLID, sections, the song
test_bigproj_more.py has the other files.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

from bigrig import Big, check, end, registry, rich, same, side, together

CASES = dict(whole=(dict(seed=1), (400_000, 150_000)), takes=(dict(seed=5, takes=1), (150_000,)), between=(dict(seed=7, odd=True), (110_000,)),
             zones=(dict(seed=1, zones=576, notes=4), (130_000,)), old=(dict(seed=10, notes=8), (170_000,)))


def main(names):
    u = Big()
    if not u.has:
        check("this build reads a big project in pieces", False)
        end()
    reg = registry(u)
    jobs, tags, sent = [], [], {}
    for n in names:
        kw, sizes = CASES[n]
        x = rich(u.base, reg, **{"notes": 14, **kw})
        if n == "old":
            x = x.replace(b'<session version="2">', b'<session version="1">', 1)
        sent[n] = x
        for f in (0, *sizes):
            jobs.append((side, (x, f, u)))
            tags.append((n, f))
    got = dict(zip(tags, together(jobs)))
    for n in names:
        for f in CASES[n][1]:
            same(f"{n}, {f:,} bytes free", got[n, 0], got[n, f], lambda k: k > 5)
        if n == "takes":
            took = [sorted(re.findall(rb'src="(lv[^"]+)"', x.replace(b"&apos;", b"'"))) for x in (sent[n], got[n, 0][3][2])]
            check("takes: all 4 are in the file saved, as they came", took[0] == took[1] and len(took[0]) == 4 and min(map(len, took[0])) > 100, [list(map(len, t)) for t in took])
        if n == "zones":
            check("zones: all 576 are in the file saved", got[n, 0][3][2].count(b'type="asset"') == 576, got[n, 0][3][2].count(b'type="asset"'))
    end()


if __name__ == "__main__":
    main(sys.argv[1:] or ["whole"])
