"""The id both banks carry (build.sh B2_ID) covers every bank-2 source file and src/b2/itcm.list.

Two builds whose bank 2 differs under ONE id take the loader and b2_present for the same payload: the screen task then
reads bank 2 by name while the loader is erasing it. src/b2/itcm.list picks which functions are linked for ITCM, so it
changes the payload without changing a source file; since 2.7 it is in the hash.

Runs build.sh's own BANK2_SRCS and B2_ID lines in a copy of src/: as it is, the id is the one in this build's payload;
one more line in any hashed file (every bank-2 source, munchi_dsp.cpp, b2head.c, itcm.list) gives another id.
NOT covered by the id: headers and .inc files. A build that differs only there keeps its id and differs in its sum, which
the pairing check, the loader's file check and its try count all use.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import shutil
import struct
import subprocess
import tempfile

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


lines = [l for l in open("build.sh").read().splitlines() if l.startswith(("BANK2_SRCS=", "B2_ID="))]
script = "\n".join(lines) + "\necho \"$B2_ID\"\necho \"$BANK2_SRCS\"\n"
with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree("src", os.path.join(tmp, "src"))

    def b2_id():
        r = subprocess.run(["sh", "-c", script], cwd=tmp, capture_output=True, text=True, check=True)
        assert not r.stderr, r.stderr
        out = r.stdout.splitlines()
        return int(out[0], 16), out[1].split()

    now, srcs = b2_id()
    magic, inside = struct.unpack("<4sI", open("out/bank2.bin", "rb").read(8))
    check(f"build.sh's id for this tree is the payload's ({now:#010x})", magic == b"BB2!" and now == inside, (magic, hex(inside)))
    files = [f"{s}.c" for s in srcs] + ["munchi_dsp.cpp", "b2head.c", "itcm.list"]
    same = []
    for f in files:
        p = os.path.join(tmp, paths.source(f))
        was = open(p, "rb").read()
        open(p, "ab").write(b"#\n")
        if b2_id()[0] == now:
            same.append(f)
        open(p, "wb").write(was)
    check(f"one more line in any of the {len(files)} files the id is made of, itcm.list included, gives another id",
          len(srcs) > 40 and not same, same)
    check("...and the files put back give this one again", b2_id()[0] == now)

print(f"{fails} failed")
sys.exit(1 if fails else 0)
