"""SCRIPT's whole language (2.13, script.h, level 2): the scripts of scriptcases.FULL read and run by the built
image, their values against those of a JavaScript engine. Then: what stops one, the cleaning of its memory at every
place, two instances, the stack, the same LFO written five ways. (Level 1: test_script_lang.py; types:
test_script_types.py; what is refused: test_script_bad.py.)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scriptcases import FULL
from scriptrig import *

STACK, STEPS, INSTRUCTIONS = (number_of("SC_CALL_" + name) for name in ("STACK", "STEPS", "INSTRUCTIONS"))
r = Rig()


def around():
    """the bytes on both sides of the instance: nobody's"""
    return bytes(r.uc.mem_read(INSTANCE - 64, 64)), bytes(r.uc.mem_read(INSTANCE + r.inst, 64))


def values(text, calls, seed=1):
    """-> the values of the calls, a text last if it stopped"""
    refused = r.load(text, seed=seed)
    if refused:
        return [refused]
    got = []
    for k in range(calls):
        value = r.call(paint=True, **quarter(k))
        depth.append((r.task_stack, text[:60]))
        if isinstance(value, str):
            return got + [r.where(value)]
        got.append(value)
        most.append(r.used)
    return got


# ---- the language
depth, most, wrong, level, outside = [], [], [], [], []
CALLS = dict(asyncmain=16, timers=16, waitloop=24, interval_clear=20, garbage=60, keepall=40)
for name, text, want in FULL:
    calls = len(want) if len(want) > 1 else CALLS.get(name, 4)
    assert r.compile(text) == "SC_OK", (name, r.text)
    level.append(r.level)
    sides = around()
    got = values(text, calls)
    if around() != sides:
        outside.append(name)
    want = want * len(got) if len(want) == 1 and not isinstance(want[0], str) else want
    if len(got) != len(want) or not all(a == b if isinstance(b, str) else same(a, b) for a, b in zip(got, want)):
        wrong.append((name, got[:8], want[:8]))
check(f"{len(FULL)} scripts: the values of a JavaScript engine, call by call, or its error at the same call",
      not wrong, wrong[:4])
LEVEL_1 = {"while_ops", "switchfall", "audio", "whole_logs", "far_powers", "remainders", "reduce", "loop"}
check("  all but eight of them, numbers and nothing else, at level 2",
      {name for (name, _, _), at in zip(FULL, level) if at == 1} == LEVEL_1, level)
check("  nothing written beside an instance", not outside, outside)
check(f"  a call's stack: {max(depth)[0]} of {STACK} bytes", max(depth)[0] <= STACK, max(depth))
check(f"  its steps: at most {max(most)}", max(most) <= STEPS, max(most))

# ---- what stops one
FOR_EVER = "[1].forEach(() => { for (;;) ; })"
for text, want in (
        ("const f = (n) => f(n + 1) + 1;\nexport default () => f(0);", "s.ts line 1: too many calls inside each other"),
        ("const all: any[] = [];\nexport default () => { for (let i = 0; i < 40; i++) all.push({ a: 1 }); return 1; };",
         "s.ts line 2: its memory is full"),
        ("export default () => { let t = 'x';\nfor (let i = 0; i < 40; i++) t += t; return 1; };",
         "s.ts line 2: its memory is full"),
        (f"export default () => {{\n{FOR_EVER}; return 1; }};", "s.ts line 2: too long, or an endless loop"),
        (f"export default () => {{ try {{ {FOR_EVER}; }} catch {{}} return 1; }};",
         "s.ts line 1: too long, or an endless loop"),
        ("export default () => 'a' + 1;", "it gives String, not a number"),
        ("export default () => ({ a: 1 });", "it gives Object, not a number"),
        ("export default () => () => 1;", "it gives Function, not a number"),
        ("const list: any = 5;\nexport default () => { for (const x of list) return x; return 1; };",
         "s.ts line 2: Number can't be gone through"),
        ("Promise.reject(new Error('at once'));\nexport default () => 1;", "s.ts line 1: at once"),
        ("const list = Array(300).fill('abcdefgh'.repeat(8));\nexport default () => list.join('').length;",
         "s.ts line 2: its memory is full"),
        ("export default class A {}", "no export default function")):
    got = values(text, 40)
    check(f"stopped: {want}", got[-1] == want, got)
elsewhere = ROOM + 0x100000
r.load("const l = { a: [1, 2] }; export default () => Object.keys(l).length * 4;")
r.uc.mem_write(elsewhere, bytes(r.uc.mem_read(ROOM, r.size)))
r.set(**quarter(0))
moved = ERRORS[r.run("sc_call", elsewhere, INSTANCE, STEPS, VALUE)]
check("its program was moved: refused; back at its place it runs on", moved == "SC_E_DAMAGED"
      and r.call(**quarter(0)) == 4.0, moved)

# ---- the memory's cleaning: the same answers wherever it comes
WORK_AND_WASTE = """const waste: any[] = []; for (let i = 0; i < FILL; i++) waste.push(i);
class Note {
  constructor(public pitch: number, public next: Note | null) {}
  get far(): number { return this.next ? 1 + this.next.far : 1; }
}
const names = new Map<string, number>(); let last: Note | null = null; let text = '';
const later: (() => number)[] = [];
export default (audio, clock) => {
  let sum = 0;
  for (let i = 0; i < 3; i++) {
    const key = 'n' + (i % 5), parts = [i, [i + 1, { deep: `${i}-${key}` }]] as any;
    names.set(key, (names.get(key) ?? 0) + i);
    last = new Note(i, i % 4 ? last : null);
    later.push(() => i * parts[0] + parts[1][1].deep.length); if (later.length > 6) later.shift();
    const { deep, ...others } = { ...parts[1][1], a: i, b: key };
    sum += deep.length + others.a + others.b.length + last.far;
  }
  text = (text + sum).slice(-20);
  const named = [...names.values()].reduce((a, b) => a + b, 0);
  return sum + later.reduce((all, f) => all + f(), 0) + named + text.length * 1000;
};"""
wrong, first, cleaned = [], None, 0
for fill in range(0, 900, 9):
    got = values(WORK_AND_WASTE.replace("FILL", str(fill)), 6)
    first = first or got
    if got != first:
        wrong.append((fill, got))
check(f"its memory cleaned at a hundred different places: the same values ({first[:3]} ..)",
      not wrong and isinstance(first[-1], float), wrong[:2])
got = values(WORK_AND_WASTE.replace("FILL", "9") + "\n", 300)
check("  three hundred calls of it: never full", len(got) == 300 and isinstance(got[-1], float), got[-2:])

# ---- .. and what it costs is counted: a call in which it comes has the steps for it
KEEP_AND_WASTE = """const keep: any[] = []; for (let i = 0; i < 180; i++) keep.push({ i });
export default () => { let sum = 0; for (let i = 0; i < 40; i++) sum += [i, i].length; return sum; };"""
assert not r.load(KEEP_AND_WASTE), r.text
costs = [(r.cost(lambda: r.call(**quarter(k))), r.used) for k in range(12)]
(plain, plain_steps), (most_of_all, most_steps) = min(costs), max(costs)
check(f"the cleaning is in the steps: {plain_steps} for {plain:,} instructions, {most_steps} for {most_of_all:,}",
      most_of_all > plain + 25000 and (most_of_all - plain) / (most_steps - plain_steps) <= INSTRUCTIONS / STEPS, costs)

# ---- an instance is its own; the same seed, the same random numbers
RANDOM = """const l = [1, 2, 3].map(() => Math.random()); let n = 0;
export default () => { n++; return l.reduce((a, b) => a + b, 0) + n * 10; };"""
one, other, again = values(RANDOM, 3, seed=5), values(RANDOM, 3, seed=6), values(RANDOM, 3, seed=5)
check("the same seed: the same numbers; another: others", one == again != other and 10 < one[0] < 13, (one, other))

# ---- the same LFO five ways
PLAIN = """export default (audio, clock) => {
  const p = clock.beats - Math.floor(clock.beats);
  return p < 0.5 ? p * 4 - 1 : 3 - p * 4;
};"""
print("     one call of a triangle LFO:")
for name, text in [("numbers, level 1", PLAIN)] + [(name, text) for name, text, _ in FULL if name.startswith("lfo_")]:
    assert not r.load(text), name
    r.call(**quarter(0))
    count = r.cost(lambda: r.call(beats=1.3))
    print(f"       {name}: level {r.level}, {count:,} instructions, {r.used} steps, a program of {r.size:,} bytes")
done()
