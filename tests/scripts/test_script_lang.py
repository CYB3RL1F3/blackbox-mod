"""SCRIPT's language (2.13, script.h, level 1): the scripts of scriptcases.NUMBERS read and run by the built image,
their values against those of a JavaScript engine. Then: files and imports, what a program tells about itself (uses,
most), an instance is its own, the cost. (Level 2: test_script_full.py; types: test_script_types.py; what is
refused, the limits: test_script_bad.py.)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scriptcases import LONG_LFO, LONG_LFO_VALUES, NUMBERS
from scriptrig import *

CALLS = (0, 1, 5, 8)                                         # world(k): four different calls
r = Rig()

# ---- the language
wrong, higher = [], []
for files, want in NUMBERS:
    files = {"s.ts": files} if isinstance(files, str) else files
    refused = r.load({name: body(text) if name == "s.ts" else text for name, text in files.items()})
    got = [refused] if refused else [r.call(**world(k)) for k in CALLS]
    want = want * len(CALLS) if len(want) == 1 else want
    if refused or not all(same(value, reference) for value, reference in zip(got, want)):
        wrong.append((files["s.ts"], got, want))
    elif r.level != 1:
        higher.append(files["s.ts"])
check(f"{len(NUMBERS)} scripts, four calls each: the values of a JavaScript engine", not wrong, wrong[:3])
check(f"  all but {len(higher)} of them at level 1", len(higher) <= 2, higher)

# ---- the examples shipped with the release: a long LFO, and the file it imports
refused = r.load(LONG_LFO)
got = [refused] if refused else [r.call(beats=k * 0.61 - 2) for k in range(len(LONG_LFO_VALUES))]
check("a long LFO with its shapes in another file: 40 places of it, a JavaScript engine's",
      all(same(value, reference) for value, reference in zip(got, LONG_LFO_VALUES)), got[:4])
check("it can be made ahead (uses: beats alone), and says how large it is",
      r.uses == USES["beats"] and r.level == 1 and 0 < r.size < 3000 and 0 < r.inst < 1500, (r.uses, r.size, r.inst))

# ---- files
LIB = "export const k = 5; export default (x: number) => x + 1;"
LIB_JS = "export const k = 5; export default (x) => x + 1"
TWO_NAMES = 'import f, { k } from "%s";\nexport default () => f(k);'
IMPORTS = [
    ("./ and no ending", "a.ts", {"a.ts": TWO_NAMES % "./lib", "lib.ts": LIB}),
    ("./ with .ts", "a.ts", {"a.ts": TWO_NAMES % "./lib.ts", "lib.ts": LIB}),
    (".js found after .ts", "a.js", {"a.js": TWO_NAMES % "./lib", "lib.js": LIB_JS}),
    ("a folder below", "a.ts",
     {"a.ts": 'import * as l from "./sub/lib";\nexport default () => l.k + 1;', "sub/lib.ts": LIB}),
    ("a folder above", "sub/a.ts",
     {"sub/a.ts": 'import { k as j } from "../lib";\nexport default () => j + 1;', "lib.ts": LIB}),
    ("one file twice, by two ways", "a.ts", {
        "a.ts": 'import { k } from "./lib";\nimport { j } from "./b";\nexport default () => k + j;',
        "b.ts": 'import { k } from "./sub/../lib.ts";\nexport const j = k - 4;', "lib.ts": LIB}),
    ("a type and a function of one file, level 2", "a.ts", {
        "a.ts": 'import { type T, Box } from "./lib";\nexport default () => new Box(5).v + (1 as T);',
        "lib.ts": "export type T = number; export class Box { constructor(public v: T) {} }"}),
]
for name, main, files in IMPORTS:
    got = r.load(files, main) or r.call(**world(0))
    check(f"import: {name}", got == 6.0, (got, r.asked))
    check("  each file asked for once", len(set(r.asked)) == len(r.asked), r.asked)

# ---- what a program tells
TOLD = [("Math.sin(clock.beats)", "beats"), ("clock.bars + clock.steps", "beats"), ("clock.seconds", "tempo"),
        ("audio.level + audio.peak", "level peak"), ("audio.samples()[3]", "samples"),
        ("audio.points(16)[3]", "points"),
        ("audio.level * clock.playing", "level playing"), ("Math.random()", "random"),
        ("clock.tempo ? 1 : clock.beats", "tempo beats")]
for text, uses in TOLD:
    r.load(f"export default (audio, clock, note) => {text};")
    want = sum(USES[name] for name in uses.split())
    check(f"uses of {text}", r.uses == want and 0 < r.most <= number_of("SC_LIGHT"), (r.uses, r.most))
r.load("""let n = 0;
function never(x) { return x + Math.random() }
export default (audio, clock, note) => { n += 1; return n };
function f(a) { return a }""")
check("a value kept from call to call is told, a function nobody calls is not", r.uses == USES["state"], r.uses)
r.load("export default (audio, clock) => { let s = 0; for (let i = 0; i < clock.beats; i++) s += i; return s };")
check("a loop: no most", r.most == 0, r.most)
r.load("export default (audio) => audio.points(32)[0] + audio.points(32)[1];")
check("points: the size asked for", r.points == 32, r.points)
for text, uses in (("(f => f(audio))(a => a.level)", "level state"),
                   ("[audio].map(a => a.samples()[0])[0]", "samples state"),
                   ("({ ...clock }).beats * 0", "beats state")):
    r.load(f"export default (audio, clock) => {text};")
    check(f"level 2, uses of {text}", r.level == 2 and r.uses == sum(USES[name] for name in uses.split()),
          (r.level, r.uses))

# ---- an instance is its own; the same seed, the same random numbers
r.load("let n = 0;\nexport default () => { n += 1; return n + Math.random() * 0.5 };", seed=7)
first = [r.call() for _ in range(5)]
r.init(7)
again = [r.call() for _ in range(5)]
r.init(8)
other = [r.call() for _ in range(5)]
check("made again: from the start, the same seed the same numbers, another seed others",
      first == again != other and [int(x) for x in first] == [1, 2, 3, 4, 5], (first, again, other))

# ---- the cost: never more than the first version's (a sine on the clock 135 instructions a call, the long LFO 4,470)
r.load("export default (audio, clock) => Math.sin(clock.beats * 2 * Math.PI);")
r.call(beats=1.3)
count = r.cost(lambda: r.call(beats=1.7))
check(f"a sine on the clock: {count} instructions a call", count <= 135)
r.load(LONG_LFO)
count = sorted(r.cost(lambda: r.call(beats=k * 0.053)) for k in range(80))[40]
check(f"the long LFO: {count:,} instructions a call", count <= 4470)
done()
