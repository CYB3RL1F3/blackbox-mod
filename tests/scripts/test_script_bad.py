"""What SCRIPT refuses (2.13, script_reader.h), the line and the words it says; what stops a script while it runs;
too big, too deep with the reader's stack painted, the card's errors, "stop". Then some thousands of damaged scripts
of both levels, the same ones each time: none may hang the reader or a run, write outside what it was given, or run
past its steps.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scriptcases import BAD, FULL, NUMBERS, STOPPED
from scriptrig import *

ARROW = "export default (audio, clock) => "                  # @D in the texts
STEPS = number_of("SC_CALL_STEPS")
MOST = {1: 20 * STEPS, 2: number_of("SC_CALL_INSTRUCTIONS")}  # .. in instructions
r = Rig()


def files_of(text):
    files = {"s.ts": text} if isinstance(text, str) else text
    return {name: part.replace("@D ", ARROW) for name, part in files.items()}


# ---- refused
wrong = [(text, r.text, want) for text, want in BAD if r.compile(files_of(text)) == "SC_OK" or r.text.rstrip() != want]
check(f"{len(BAD)} refusals: the file, the line, the words", not wrong, wrong[:4])

# ---- stopped
wrong = []
for text, want in STOPPED:
    got = r.load(files_of(text))
    if not got:
        value = r.call(beats=1.5)
        got = r.where(value) if isinstance(value, str) else f"{value:g}"
    if got.rstrip() != want:
        wrong.append((text, got, want))
check(f"{len(STOPPED)} that stop while they run", not wrong, wrong[:4])
for level, text in ((1, "const a = [1, 2]; for (let i = 0; i < 1e9; i++) a[i % 2] = i; return 1;"),
                    (2, "const a = { x: 1 }; for (let i = 0; i < 1e9; i++) a.x = i; return [a].length;")):
    r.load(body(text))
    count = r.cost(lambda: r.call())
    check(f"an endless loop at level {level} ends after the steps it is given ({r.used:,}; {count:,} instructions)",
          r.level == level and STEPS <= r.used < STEPS + 300 and count < MOST[level], (r.level, r.used, count))
r.load(ARROW + "{ const a = [1, 2]; a[clock.beats] = 7; return a[0] + a[1] }")
before = bytes(r.uc.mem_read(INSTANCE, r.inst + 4096))
PLACES = (-1.0, 2.0, 0.5, 1e18, -1e18, math.nan, math.inf, 4294967296.0)
ends = [r.call(beats=place) for place in PLACES]
after = bytes(r.uc.mem_read(INSTANCE, r.inst + 4096))
check("written outside an array: stopped, and nothing written",
      ends == ["SC_E_PLACE"] * len(PLACES) and before[r.inst:] == after[r.inst:], ends)

# ---- too big
MANY = {"s.ts": "".join(f'import {{ v{i} }} from "./f{i}";\n' for i in range(32)) + ARROW + "v1",
        **{f"f{i}.ts": f"export const v{i} = {i};" for i in range(32)}}
HALF = "/*" + "x" * (TEXT_MAX // 2) + "*/"
TOO_BIG = [
    ("33 files", MANY, "s.ts line 32: over 32 files"),
    ("500 KB and a byte", ARROW + "1;" + " " * (TEXT_MAX - len(ARROW) - 1), "s.ts line 1: the script is over 500 KB"),
    ("500 KB in two files", {"s.ts": 'import "./a";\n' + ARROW + "1;" + HALF, "a.ts": HALF},
     "a.ts line 1: the script is over 500 KB"),
    ("a loop of 36,000 operations at level 2",
     ARROW + "{ let s = 0; const t = new Map();\nwhile (s < 9) {\n" + "s=s*s+s*s;\n" * 12000 + "}\nreturn s; }",
     "s.ts line 12003: the script is too big"),
]
for what, text, want in TOO_BIG:
    r.compile(text)
    check(f"too big: {what}", r.text == want, r.text)
MANY["s.ts"] = MANY["s.ts"].replace('import { v31 } from "./f31";\n', "")
check("32 files, 500 KB: read", r.compile(MANY) == "SC_OK"
      and r.compile(ARROW + "1;" + " " * (TEXT_MAX - len(ARROW) - 2)) == "SC_OK", r.text)

# ---- paths
for length in (119, 120, 121, 122, 126, 127):
    name = "f" * (length - len("\\Scripts\\") - 3) + ".ts"
    check(f"a script whose path has {length} letters", r.compile({name: ARROW + "3;"}) == "SC_OK", r.text)
r.compile({"s.ts": 'import "./' + "f" * 118 + '";\n' + ARROW + "1;"})
check("an import whose path would be too long: no such file", r.text.startswith("s.ts line 1: no file ./fff"), r.text)

# ---- the caller says stop, or its card fails
LONG_TEXT = {"s.ts": 'import { k } from "./a";\n' + "// words\n" * 900 + ARROW + "k + [clock].length;",
             "a.ts": "export const k = 1;\n" * 1 + "// more\n" * 900}
r.compile(LONG_TEXT)
times, said = r.works, set()
for time in range(1, times + 1):
    said.add(r.compile(LONG_TEXT, stop_at=time))
check(f"asked to stop at each of the {times} times it asks: it does, at once", said == {"SC_E_CANCEL"}
      and r.works == times, (said, r.works))
said = {r.compile(LONG_TEXT, fail_at=piece) for piece in range(1, 9)}
check("the card fails at any of its pieces: that error", said == {"SC_E_CARD"}, said)

# ---- as deep as it may be: every kind of nesting, the stack painted. (before, opening, middle, closing, after)
IN_X = ARROW + "{ let x = 0; "
LIST = "const a = [1, 2];\n" + ARROW
NESTING = {
    "( )": (ARROW, "(", "1", ")", ""),
    "f(f(": ("const f = (x, y) => x + y;\n" + ARROW, "f(1, ", "1", ")", ""),
    "1 + (": (ARROW, "1 + 2 * (", "1", ")", ""),
    "a[a[": ("const a = [0, 1];\n" + ARROW, "a[", "0", "]", ""),
    "x = (x = ": (IN_X + "return ", "x = 1 + (", "1", ")", " }"),
    "a[0] += ": (ARROW + "{ const a = [1]; return ", "a[0] += 1 + (", "1", ")", " }"),
    "? :": (ARROW, "1 > clock.beats ? ", "1", " : 2", ""),
    "? : in the middle": (ARROW, "(clock.beats ? 1 : ", "1", ")", ""),
    "&& ||": (ARROW, "(clock.beats > 1 && clock.tempo || ", "clock.beats < 1", ")", ""),
    "Math.max(": (ARROW, "Math.max(1, clock.beats, ", "1", ")", ""),
    "[ ]": (ARROW + "[", "Math.max(1, [2, ", "3", "][1])", "][0]"),
    "{ }": (ARROW + "{ ", "{ let q = 1; ", "", "}", " return 1 }"),
    "if": (IN_X, "if (clock.beats) { ", "x++;", " } else x = 3;", " return x }"),
    "if without { }": (IN_X, "if (clock.beats) ", "x++;", "", " return x }"),
    "for": (IN_X, "for (let i = 0; i < 2; i++) { ", "x++;", " }", " return x }"),
    "for of": (IN_X, "for (const q of [1, 2]) { ", "x++;", " }", " return x }"),
    "while": (IN_X, "while (x < 5) { ", "x++;", " }", " return x }"),
    "do": (IN_X, "do { ", "x++;", " } while (x < 5)", " return x }"),
    "switch": (IN_X, "switch (x) { case 0: ", "x++;", " }", " return x }"),
    "try": (IN_X, "try { ", "x++;", " } catch { x = 3 }", " return x }"),
    "functions, arrow": (ARROW + "{ ", "const f = (a, b = 2) => { ", "", " return 1; };", " return 1 }"),
    "functions": (ARROW + "{ ", "function f(a, [b, c]) { ", "", " return 1; }", " return 1 }"),
    "functions as values": (ARROW, "(() => { return ", "1", " })()", ""),
    "functions as values, short": (ARROW, "(() => ", "1", ")()", ""),
    "classes": (ARROW + "{ ", "class A { f() { ", "", " } }", " return 1 }"),
    "objects": (ARROW + "{ const o = ", "{ a: ", "1", " }", "; return 1 }"),
    "objects of functions": (ARROW + "{ const o = ", "{ a: () => { const o = ", "1", " } }", "; return 1 }"),
    "forEach": ("const a = [1, 2];\n" + IN_X, "a.forEach((y) => { ", "x++;", " });", " return x }"),
    "map in map": (LIST, "a.map(x => 1 + ", "1", ")[0]", ""),
    "reduce": (LIST, "a.reduce((s, x) => s + ", "1", ", 0)", ""),
    "reduce's start": (LIST, "a.reduce((s, x) => s + 1, 1 + ", "1", ")", ""),
    "patterns": (ARROW + "{ ", "const { a = () => { ", "", " return 1 } } = clock;", " return 1 }"),
    "patterns in patterns": (ARROW + "{ const ", "{ a: ", "b", " = 1 }", " = clock; return b }"),
    "templates": (ARROW, "`${1 + ", "1", "}`", ".length"),
    "a.b.c": (ARROW + "{ const o: any = {}; return o", "?.a", "", "", " }"),
    "types": ("type A = ", "{ a: [", "1", "] }", ";\n" + ARROW + "1;"),
    "types of functions": ("type A = ", "(a: ", "1", ") => void", ";\n" + ARROW + "1;"),
    "generics": ("type A = ", "Array<", "1", ">", ";\n" + ARROW + "1;"),
    "prefixes": (ARROW, "- ", "1", "", ""),
    "typeof": (ARROW, "typeof ", "1", "", ""),
    "new": (ARROW, "new (", "Map", ")", ""),
}
# no bracket: as many as there is stack for, or without an end
ENDLESS = {"if without { }", "a.b.c", "prefixes", "typeof"}
DEEP_ENOUGH = {"templates": 15}                              # 16 of them is their own limit
worst, worst_of_task = (0, ""), 0
for name, (before, opening, middle, closing, after) in NESTING.items():
    seen, end, deepest = 0, "", 0
    for times in (15, 20, 40, 62, 65, 3000):
        end = r.compile(before + opening * times + middle + closing * times + after, paint=True)
        seen, worst_of_task = max(seen, r.stack), max(worst_of_task, r.task_stack)
        if end != "SC_OK":
            break
        deepest = times
    worst = max(worst, (seen, name))
    check(f"too deep: {name} (up to {deepest}; {seen:,} bytes of stack)",
          (end == "SC_E_DEEP" or name in ENDLESS) and deepest >= DEEP_ENOUGH.get(name, 20)
          and seen <= READER_STACK - 256, (r.text, seen))
print(f"     the most: {worst} of {READER_STACK:,}; {worst_of_task} bytes of the task's own")

# ---- damaged scripts
PIECES = ("( ) [ ] { } , ; : ? . ... => = == === + - * / % ** ++ -- += && || ?? ?. ! ~ < > <= << >>> 1 0 "
          "1e9 0.5 'a' ` ${ \" /* // \n const let var function return if else for while do switch case "
          "default break continue of in new enum import export from as type interface true false null "
          "undefined NaN Math . max sin clock audio beats samples points a b x i s f length map reduce "
          "forEach fill at @ # \\ é class extends super this static get set async await try catch finally "
          "throw typeof instanceof delete void constructor push then Promise Map Object keys String wait "
          "setTimeout Infinity namespace declare satisfies").split(" ")


class Damage:
    """the same damage each time"""
    def __init__(self, seed):
        self.state = seed

    def below(self, limit):
        self.state = (self.state * 1103515245 + 12345) & 0x7FFFFFFF
        return (self.state >> 8) % limit

    def piece(self):
        return PIECES[self.below(len(PIECES))]

    def of(self, text):
        for _ in range(1 + self.below(2)):
            at, kind, other = self.below(len(text) + 1), self.below(6), self.below(len(text) + 1)
            text = [lambda: text[:at] + text[at + 1 + self.below(8):],
                    lambda: text[:at] + " " + self.piece() + " " + text[at:],
                    lambda: text[:at] + self.piece() + text[at + 1:],
                    lambda: text[:at] + text[min(at, other):max(at, other)][:200] + text[at:],
                    lambda: text[:at] + chr(32 + self.below(96)) + text[at:],
                    lambda: text[:at]][kind]()
        return text


def sides():
    """the bytes around what the reader and a run are given: nobody's"""
    return [bytes(r.uc.mem_read(at, 64)) for at in (ROOM - 64, ROOM + SMALL_ROOM, INSTANCE - 64, INSTANCE + 0x10000)]


SMALL_ROOM, TIMES = 0x18000, 3000                            # every other one in a room of any size up to that
SEEDS = [body(text) for text, _ in NUMBERS if isinstance(text, str)] + [text for _, text, _ in FULL]
damage, faults = Damage(20130101), []
counts = dict.fromkeys(("refused", "ran", "stopped", "level 2"), 0)
r.noise()
around = sides()
for turn in range(TIMES):
    text = damage.of(SEEDS[damage.below(len(SEEDS))])
    try:
        if r.compile(text, room=damage.below(SMALL_ROOM // 8) * 8 if turn % 2 else SMALL_ROOM) != "SC_OK":
            counts["refused"] += 1
            if not r.text or r.text.startswith("the script is damaged"):
                faults.append((text, r.text))
            continue
        counts["level 2"] += r.level == 2
        value = r.init(3)
        if value == "SC_OK":
            counts["ran"] += 1
            value = [r.call(**world(k)) for k in (1, 4)][-1]
            if r.used > STEPS + 3000:
                faults.append((text, "too long", r.used))
        counts["stopped"] += isinstance(value, str) and value != "SC_OK"
        if sides() != around:
            faults.append((text, "outside"))
    except Exception as error:
        faults.append((text, repr(error)))
check(f"{TIMES:,} damaged scripts: {counts}; nothing written outside, no fault", not faults and counts["ran"] > 100,
      faults[:3])
done()
