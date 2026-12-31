"""The recorded note's mark costs nothing on any other add / update post (CYBER2.6, src/seqs/seqfix.c seq_set,
patches/seqfix.py), under Unicorn.

The note stock's REC records keeps stock's index (test_recfix.py, test_recedit.py). It is told apart by the post's word
+0x20 (the note-seq add's third argument): the recorder's send (FUN_080a02c0 @0x080a074c) passes the cell's id there,
reordered in place (3 instructions for 3), and seq_set keeps stock's index for the add whose word is the sequence's own
id. The engine's add / update post FUN_0804c798 itself stays stock's for every caller (the roll, EUCLID, the length,
UNDO, paste, the project load): its bytes, its instructions and the message it sends.
Before (2.6 first cut): its entry branched to sf_post_tag (word = r3 XOR the cell's id) for every post, 2 more
instructions a post (test_guicost.py's pad view, 48 posts: +144).
Real firmware runs for: FUN_0804c798 on the stock image and on the patched one (its queue send FUN_08051788 stubbed,
the message recorded); seq_set against stock's own method 0x0805c0d8 on the same pattern (the sorted insert
FUN_08063b38 and its helpers run), bank 2 loaded and erased.
NOT checked here: the end-to-end recording path (test_recfix.py, test_recedit.py).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_CODE

from emu import RET, STACK, Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
STOCK = "firmware/BLACKBOX-3.1.9.bin"
BASE = 0x08040000
POST, POST_END, QSEND = 0x0804C798, 0x0804C7E8, 0x08051788
REC_BL = 0x080A074C
CALLERS = (0x08097E2C, 0x08097EBE, 0x080980CA, 0x0809870C, 0x08098BB2, 0x08098C50, 0x0809C1AA)   # every other stock BL
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


stock, img = open(STOCK, "rb").read(), open(IMAGE, "rb").read()
at = lambda b, a, n: b[a - BASE:a - BASE + n]

# --- static: the post and every other caller's call are stock's bytes; the recorder's call has stock's length
check("FUN_0804c798 (the add / update post) is stock's, entry included (0x0804c798..0x0804c7e8)",
      at(img, POST, POST_END - POST) == at(stock, POST, POST_END - POST), at(img, POST, 8).hex())
bad = [hex(a) for a in CALLERS if at(img, a - 0x14, 0x18) != at(stock, a - 0x14, 0x18)]
check(f"its {len(CALLERS)} other stock callers set up their arguments and call it as stock (20 bytes before each BL "
      f"and the BL)", not bad, bad)
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
ins = lambda b: [(i.mnemonic, i.op_str) for i in md.disasm(at(b, 0x080A0740, REC_BL + 4 - 0x080A0740), 0x080A0740)]
si, pi = ins(stock), ins(img)
check(f"the recorder's send: as many instructions as stock ({len(pi)} vs {len(si)}), the same BL to FUN_0804c798, "
      f"r3 = r1 (the cell's id) at it", len(pi) == len(si) and pi[-1] == si[-1] and ("mov", "r3, r1") in pi
      and ("movs", "r3, #0") not in pi, pi)


# --- dynamic: FUN_0804c798's instructions and its message, stock image vs patched, for the words stock posts
def post_run(path, r1, r3, layer):
    e = Emu(path, "out/cave.elf")
    eng, ev = 0x24040000, 0x24030000
    e.uc.mem_write(eng + 0x9A74, struct.pack("<I", 0x24031000))
    e.uc.mem_write(ev, bytes(range(1, 0x19)))
    msg, n = {}, [0]
    e.stub(QSEND, lambda: msg.setdefault("m", bytes(e.uc.mem_read(e.arg(1), 0x30))))
    e.uc.mem_write(STACK, struct.pack("<I", layer))
    e.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: n.__setitem__(0, n[0] + (a != RET)))   # every one, wherever it runs
    e.call(POST, eng, r1, ev, r3)
    return n[0], msg.get("m")


cases = [(0x10000, 0, 0), (0x10203, 0, 3), (0x10000, 0x7000, 1), (0x10302, 0x24028D44, 2), (0x20303, 0x10303, 0)]
diff = []
for r1, r3, layer in cases:
    a, b = post_run(STOCK, r1, r3, layer), post_run(IMAGE, r1, r3, layer)
    if a != b or a[1] is None or struct.unpack_from("<I", a[1], 0x20)[0] != r3:
        diff.append((hex(r1), hex(r3), a[0], b[0]))
n_stock = post_run(STOCK, 0x10000, 0, 0)[0]
check(f"COST: a post (the roll's, EUCLID's, any but the recorder's) runs stock's {n_stock} instructions in "
      f"FUN_0804c798 and sends stock's message, word +0x20 = its r3 ({len(cases)} cases: words 0, an event id, the app "
      f"word, another cell's id)", not diff, diff)

# --- seq_set: stock's index only for the add whose word is the sequence's own id, REC on; bank 2 loaded and erased
SEQ, HANDLES, POOLOBJ, POOL, EVT, CLOCK = 0x24040000, 0x24044000, 0x24045000, 0x24046000, 0x24048000, 0x24049000
PAT0, CELL = 0x24040000 + 0x320, 0x10102


def seq_rig(b2):
    e = Emu(IMAGE, "out/cave.elf")
    e.uc.mem_map(0x38800000, 0x1000)
    e.uc.mem_map(0x58024000, 0x1000)
    if not b2:
        e.uc.mem_write(0x08100000, bytes(0xC0000))
    now = {"v": 0}

    def clock():
        e.uc.mem_write(e.arg(0), struct.pack("<q", now["v"]))
        e.ret(e.arg(0))
    e.stubs[0x08069C94] = clock
    e.stub(0x0805D1D8)
    return e, now


def one(e, now, fn, tag, rec, sts=(0, 960, 1920, 2880), at_=1000, ev=(980, 500)):
    e.uc.mem_write(SEQ, bytes(0x1000))
    e.uc.mem_write(POOL, bytes(0x18 * 64))
    for i, st in enumerate(sts):
        e.uc.mem_write(POOL + 0x18 * i, struct.pack("<BBHIII", 1, 0, 0, st, 480, 100 + i) + bytes(8))
        e.uc.mem_write(HANDLES + 2 * i, struct.pack("<H", i))
    e.uc.mem_write(PAT0 + 0xC, struct.pack("<IIIII", HANDLES, len(sts), sum(1 for s in sts if s < at_), 0, POOLOBJ))
    e.uc.mem_write(POOLOBJ, struct.pack("<IIHH", POOL, len(sts), len(sts), 64))
    e.uc.mem_write(PAT0 + 0x38, struct.pack("<q", 0))
    e.w32(SEQ + 0xC20, PAT0)
    e.w32(SEQ + 0x18, CELL)
    now["v"] = at_
    e.uc.mem_write(0x2405FF70 + 13, b"\x80")
    e.uc.mem_write(CLOCK, struct.pack("<q", 0))
    e.call("seq_play", SEQ, CLOCK, 0, 0)
    e.uc.mem_write(SEQ + 0x51, bytes([rec]))
    e.uc.mem_write(EVT, struct.pack("<BBHIII", 1, 0, 0, ev[0], 480, ev[1]) + bytes(8))
    n = [0]
    h = e.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: n.__setitem__(0, n[0] + 1))
    e.call(0x0805C0D8 if fn == "stock" else "seq_set", SEQ, EVT, tag, 0)
    e.uc.hook_del(h)
    return struct.unpack("<II", bytes(e.uc.mem_read(PAT0 + 0x10, 8))), n[0]


res = {}
for b2 in (True, False):
    t = "bank 2 live" if b2 else "bank 2 erased"
    e, now = seq_rig(b2)
    want, n_st = one(e, now, "stock", CELL, 1)
    got, n_rec = one(e, now, "seq_set", CELL, 1)
    check(f"{t}: REC on, the word = the sequence's id (the recorder's note, 980 behind the playhead 1000): stock's "
          f"index {want}", got == want and got == (5, 3), (got, want))
    others = {hex(w): one(e, now, "seq_set", w, 1)[0] for w in (0, 0x7000, 0x10000, CELL ^ 1, 0x20303, 0x24028D44)}
    check(f"{t}: REC on, any other word (0 as the roll and EUCLID post, an event id, another cell's id, the app "
          f"word): the fix (index 2: the note within the grace plays) {others}",
          all(v == (5, 2) for v in others.values()), others)
    off = one(e, now, "seq_set", CELL, 0)[0]
    check(f"{t}: REC off, the same word: the fix as before {off}", off == (5, 2), off)
    check(f"COST {t}: seq_set on the recorder's note, {n_rec} instructions against stock's method's {n_st} "
          f"(ceiling +12: the check, the byte, the id)", n_rec <= n_st + 12, (n_rec, n_st))
    res[b2] = (got, others, off)
check("bank 2 erased == bank 2 live", res[True] == res[False], res)

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
