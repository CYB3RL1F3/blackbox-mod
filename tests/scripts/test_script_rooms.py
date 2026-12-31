"""SCRIPT's reader in every room it may be given (2.13, script_files.c, is_free): one small script of each level is
read on this computer (scripthost.c and the reader's own sources) in rooms of 0, 8, 16 .. bytes, between two pages
nobody may touch. Up to one size the answer is "not enough memory", from there on the program, the same bytes each
time; nothing is written outside. Then the same in the built image, for some of the sizes. (Before, what level 1 had
noted was still looked up once level 2 had written over it.)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import subprocess
import tempfile

from scriptrig import *

SCRIPTS = {
    "numbers.ts": """const shape = [0, 0.5, 1]; let kept = 0;
const wrap = (x: number) => x - Math.floor(x);
export default (audio, clock) => {
  kept += 0.25; const p = wrap(clock.beats); return shape[Math.floor(p * 3)] * 2 + kept * 0.125; };
""",
    "whole.ts": """class Voice {
  phase = 0; constructor(readonly rate: number) {} next() { return (this.phase = (this.phase + this.rate) % 1); } }
const voices = [0.25, 0.4, 0.33].map(rate => new Voice(rate)), names = ['one', 'two'];
export default (audio, clock) => {
  try { return voices.reduce((sum, voice) => sum + voice.next(), 0) + names.join('-').length * 1.5; }
  catch (e) { return e.message.length; }
};
""",
}
LEVELS = {"numbers.ts": 1, "whole.ts": 2}

# ---- on this computer: every size
sources = re.findall(r"\bscript_\w+", "".join(re.findall(r'^BANK2_SRCS=.*', open("build.sh").read(), re.M)))
with tempfile.TemporaryDirectory() as folder:
    for name, text in SCRIPTS.items():
        open(f"{folder}/{name}", "w").write(text)
    host = f"{folder}/scripthost"
    subprocess.run(["clang", "-DREADER_STACK=0x8000u", "-O1", "-std=gnu11", "-Wno-unknown-pragmas", "-Wno-trigraphs",
                    "-Isrc", "-o", host, "tests/rigs/scripthost.c",
                    *(paths.source(source + ".c") for source in sources)], check=True)
    said = subprocess.run([host, folder, *SCRIPTS], capture_output=True, text=True).stdout.splitlines()
check("nothing written or read outside a room", not any(line.startswith("FAULT") for line in said), said)
for name in SCRIPTS:
    changes = [line.split()[1:] for line in said if line.startswith(name)]
    errors = [ERRORS[int(error)] if int(error) < len(ERRORS) else error for _, error, _ in changes]
    check(f"{name}: not enough memory up to {int(changes[-1][0]) - 8:,} bytes, from there on the same program",
          errors == ["SC_E_ROOM", "SC_OK"], changes)

# ---- the built image: every size around the first that is enough, then in larger steps
r = Rig()
for name, text in SCRIPTS.items():
    less, enough = 0, ROOM_MOST
    while enough - less > 8:
        middle = (less + enough) // 2 & ~7
        less, enough = (less, middle) if r.compile(text, room=middle) == "SC_OK" else (middle, enough)
    r.compile(text)
    program, wrong = bytes(r.uc.mem_read(ROOM, r.size)), []
    outside = [bytes(r.uc.mem_read(at, 64)) for at in (ROOM - 64, ROOM + ROOM_MOST)]
    for room in [*range(0, enough - 0x800, 0x200), *range(enough - 0x800, enough + 0x800, 8),
                 *range(enough + 0x800, enough + 0x8000, 0x68)]:
        after, expected = bytes(r.uc.mem_read(ROOM + room, 64)), "SC_OK" if room >= enough else "SC_E_ROOM"
        answer = r.compile(text, room=room)
        is_same = room < enough or bytes(r.uc.mem_read(ROOM, r.size)) == program
        if answer != expected or not is_same or bytes(r.uc.mem_read(ROOM + room, 64)) != after:
            wrong.append((room, answer, is_same))
    check(f"{name}, level {LEVELS[name]}: in the image it needs {enough:,} bytes, the same program from there on",
          not wrong and r.level == LEVELS[name], (r.level, wrong[:4]))
done()
