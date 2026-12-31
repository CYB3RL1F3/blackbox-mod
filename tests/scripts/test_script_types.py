"""TypeScript's types in SCRIPT (2.13, script_types.c): scriptcases.TYPES, a file with every form of type, gives
what the same file gives without them, and what a JavaScript engine gives; what only a type is leaves no operation
in the program, at either level; a type written wrong is refused with its line.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scriptcases import FULL, NUMBERS, TYPES, TYPES_BARE, TYPES_VALUES
from scriptrig import *

r = Rig()


def run(files, main):
    refused = r.load(files, main)
    return [refused] if refused else [r.call(**quarter(k)) for k in range(len(TYPES_VALUES))]


def program_of(text):
    """-> its level, its operations, how many functions, variables and constants"""
    assert r.compile(text) == "SC_OK", (r.text, text)
    count, constants, variables = struct.unpack("<III", r.uc.mem_read(ROOM + 40, 12))
    functions, = struct.unpack("<I", r.uc.mem_read(ROOM + 72, 4))
    return r.level, bytes(r.uc.mem_read(ROOM + 88, 8 * count)), functions, variables, constants


# ---- every form
got = run(TYPES, "every.ts")
check(f"a file with every form of type ({len(TYPES['every.ts']):,} letters)", all(map(same, got, TYPES_VALUES))
      and len(got) == len(TYPES_VALUES), got)
steps = r.used
got = run(TYPES_BARE, "every.js")
check("the same file without them", all(map(same, got, TYPES_VALUES)) and len(got) == len(TYPES_VALUES), got)
check(f"the same work in a call ({steps} steps)", steps == r.used, r.used)

# ---- what a type costs: nothing
ONLY_TYPES = [
    ("let x = 1;", "let x: number = 1;"),
    ("let x = 1;", "let x = 1 as number;"),
    ("let x = 1;", "let x = <number>1;"),
    ("let x = 1;", "let x = 1 satisfies number;"),
    ("let x = 1;", "let x = 1!;"),
    ("let x = 1;", "type A = { a: number; b?: [string, ...A[]] }; let x = 1;"),
    ("let x = 1;", "interface A<T> extends B { (x: T): void; new (x: T): A<T>; readonly [key: string]: T } let x = 1;"),
    ("let x = 1;",
     "declare const y: number; declare function g(x: number): void; declare class C { x: number } let x = 1;"),
    ("let x = 1;", "declare module 'm' { export const z: number } declare global { interface W { a: 1 } } let x = 1;"),
    ("const f = (a, b) => a * b; let x = f(1, 2);",
     "const f = <T,>(a: number, b?: number): number => a * b; let x = f(1, 2);"),
    ("function f(a) { return a + 1 } let x = f(1);",
     "function f(a: number): number; function f(a: any): number { return a + 1 } let x = f(1);"),
    ("const l = [1, 2]; let x = l[1];", "const l: readonly number[] = [1, 2] as const; let x = l[1]!;"),
    ("class A { v = 2; f(a) { return a * this.v } } let x = new A().f(2);",
     "abstract class A<T = number> implements B { public readonly v: number = 2; declare w: T; abstract g(): void; "
     "protected f(this: A, a: number): number { return a * this.v } } let x = new A<number>().f(2);"),
    ("const m = new Map([['a', 1]]); let x = m.get('a');",
     "const m: Map<string, number> = new Map<string, number>([['a', 1]]); let x = m.get('a')!;"),
    ("const f = async (a) => a; let x = 1; f(2);",
     "const f = async <T,>(a: T): Promise<T> => a; let x = 1; f<number>(2);"),
    ("let x = 1; try { throw 5 } catch (e) { x = e }",
     "let x = 1; try { throw 5 } catch (e: unknown) { x = e as number }"),
]
END = "\nexport default (audio, clock) => x + clock.beats;"
wrong = [(bare, typed) for bare, typed in ONLY_TYPES if program_of(bare + END) != program_of(typed + END)]
check(f"{len(ONLY_TYPES)} pairs with and without types: the same operations", not wrong, wrong[:2])

# ---- the same reader for .js files: the scripts without types, under the other name
plain = [text for _, text, _ in FULL
         if not re.search(r"\b(as|enum|interface|type|public|readonly)\b|: \w+[ ,;)=\[]|<\w+>|!", text)]
wrong = []
for text in plain[:20] + [body(text) for text, _ in NUMBERS[:20]]:
    program = program_of(text)
    if r.compile({"s.js": text}) != "SC_OK" or program_of(text) != program:
        wrong.append(text)
check(f"{len(plain[:20]) + 20} scripts named .js: the same programs", not wrong and len(plain) >= 20, wrong[:2])

# ---- written wrong
WRONG = [("type A = { x: number\n;", 3), ("type A = [number\n;", 2), ("type A = number |\n;", 2),
         ("type = 5 number;", 1), ("interface A { x: }", 1),
         ("interface A extends { }", 2), ("let x: = 5;", 1), ("const f = (a: number b: number) => a;", 1),
         ("const f = <T(a: T) => a;", 1),
         ("type A<T = T;", 1), ("type A = T extends U ? 1;", 1), ("type A = { [K in ]: 1 };", 1),
         ("function f(a: number): ;", 1),
         ("let a: `x${number;\n", 1), ("class A<T { }", 1), ("class A implements { }", 2), ("let x = 1 as;", 1),
         ("let x = <number 1;", 1),
         ("type A = (a: number => void;", 1), ("enum A { b c }", 1), ("import type { A from './b';", 1)]
wrong = []
for text, line in WRONG:
    result = r.compile(text + "\nexport default () => 1;\n")
    said = re.match(r"s\.ts line (\d+): ", r.text)
    if result != "SC_E_SYNTAX" or int(said[1]) != line:
        wrong.append((text, r.text))
check(f"{len(WRONG)} types written wrong: refused with their line", not wrong, wrong)
done()
