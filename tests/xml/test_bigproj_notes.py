"""Projects with 2,048 / 4,096 / 8,192 / 16,384 notes (256 in each of the 64 patterns), which hung the unit (bigproj.c reads
them in pieces). The engine's store has 16,384 places, 1,024 of them for the song's sections: 15,360 notes are what a project can
count on, 16,384 go in here as the first project after a boot. The whole firmware, RAM noise at power-on. Each: loaded; the app and
the engine hold every note of the file, each in its pattern; played, the first pattern's notes start; saved, the file has every
note again; the memory the load took is all back; a small project then loads the usual way. Lowest free memory on
the way: about half of what was free (a text that takes less than half is brought in and counted first)"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE

from bigrig import HEAP_TOP, PERM_LOW, Big, check, end, lay, note, project, together

CELLS = [(r, c) for r in range(4) for c in range(4)]


def events(n, seed):
    ev = [note((i * 7 + seed) % 16, (i * 5 + seed) % 128, 0x100 | (i + seed) % 16, 1 + i % 3, 1 + (i * 3) % 127, off=i * 3 % 900) for i in range(n)]
    return sorted(ev, key=lambda t: int(re.search(r'strtks="(\d+)"', t)[1]))


def seqs(n):
    return {(r, c): [lay(dict(seqplayenable=1), events(n // 64, r * 16 + c * 4 + l)) for l in range(4)] for r, c in CELLS}


def held(xml):
    """(row, column, layer) -> its events, whatever their attributes' order"""
    out = {}
    for m in re.finditer(r'<cell row="(\d)" column="(\d)" layer="1" seqsublayer="(\d)".*?</cell>', xml.decode("utf-8-sig"), re.S):
        ev = [dict(re.findall(r'(\w+)="([^"]*)"', e)) for e in re.findall(r"<seqevent ([^>]*)/>", m[0])]
        out[tuple(map(int, m.groups()))] = sorted(tuple(sorted(e.items())) for e in ev)
    return out


def one(u, n):
    x = project(u.base, seqs(n), 120)
    free = u.free()
    low = [free]
    at = u.uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc, a, ad, sz, v, d: low.append((v if ad == HEAP_TOP else u.r32(HEAP_TOP)) - (v if ad == PERM_LOW else u.r32(PERM_LOW))),
                       begin=HEAP_TOP, end=PERM_LOW + 3)
    got = u.open(x, 30)
    u.uc.hook_del(at)
    u.find()
    app = {rc: [len(u.notes(u.store(rc, l) + 0x18)) for l in range(4)] for rc in CELLS}
    eng = {rc: [len(p[4]) for p in u.engine(rc)[0][:4]] for rc in CELLS}
    after = u.free()
    saved = u.s.save_project()[2]
    ons = []
    at = u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: ons.append(1), begin=0x0805CEF4, end=0x0805CEF4)
    snd = u.sound(60)
    u.uc.hook_del(at)
    small = u.open(u.base, 20)
    return dict(size=len(x), got=got, app=app, eng=eng, free=(free, min(low), after, u.free()), same=held(saved) == held(x), kept=sum(map(len, held(saved).values())),
                ons=len(ons), loud=len(set(snd)), small=small)


def main(sizes):
    u = Big()
    for n, r in zip(sizes, together([(one, (u, n)) for n in sizes])):
        full = [[n // 64] * 4] * 16
        check(f"{n:,} notes ({r['size']:,} bytes): loaded, in {r['got'][1]} pieces", r["got"][0] == [1] and r["got"][1] > 3, r["got"])
        check(f"{n:,}: every pattern's notes in the app and in the engine", list(r["app"].values()) == full and list(r["eng"].values()) == full, (r["app"], r["eng"]))
        check(f"{n:,}: saved again, the same notes", r["same"] and r["kept"] == n, r["kept"])
        check(f"{n:,}: it plays ({r['ons']} notes started in 60 blocks)", r["ons"] >= 16 and r["loud"] > 200, (r["ons"], r["loud"]))
        check(f"{n:,}: free memory {r['free'][0]:,}, {r['free'][1]:,} at the least, all back after it", r["free"][1] >= 700_000 and r["free"][0] == r["free"][2], r["free"])
        check(f"{n:,}: a small project after it, the usual way", r["small"] == ([1], 0) and r["free"][3] == r["free"][0], (r["small"], r["free"]))
    end()


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]] or [2048, 4096, 8192, 16384])
