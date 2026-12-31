"""SCRIPT's ceiling bounds the TIME of a call (2.13, script_faults.c, take_quarters). Whatever a script does, one
sc_call ends, with its value or with "too long", within SC_CALL_INSTRUCTIONS, the cleaning of its memory included.
Every function and every operation built in is run in an endless loop in the built image: on short values, on
middling ones, and on the longest text, list, object and map the script's memory can hold.
(Before, a step could be 9,424 instructions: one call of a loop of String(1e300 / 3) took 37.7 million.)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
from multiprocessing import Pool

from scriptrig import Rig, check, done, number_of, quarter

MOST = number_of("SC_CALL_INSTRUCTIONS")
AT_ONCE = 3                                                  # processes, each with a rig of its own
rig, known = None, {}

# ---- what the loops work on. A script gets only what its loop names, so that each may take the whole memory.
VALUES = {
    "T": "const T = 'abcdefghij'.repeat(TENS);",
    "U": "const U = T.slice(0, -1) + '!';",
    "V": "const V = T.slice(0, 5) + T.slice(5);",
    "W": "const W = ' '.repeat(10 * TENS) + 'x';",
    "A": "const A = 'a'.repeat(10 * TENS);",
    "B": "const B = 'a'.repeat(5 * TENS) + 'b';",
    "N": "const N = '7'.repeat(10 * TENS);",
    "L": "const L: any[] = Array.from({ length: ITEMS }, (x, i) => i);",
    "R": "const R = L.map(i => i * 1.37 + 1 / 3);",
    "X": "const X = L.map(i => 'n' + i);",
    "P": "const P: any[] = []; for (let i = 0; i < ITEMS; i++) P.push([i, i]);",
    "D": "const D: any = [[[[1, 2], 3], [4]], 5, [6, [7]]];",
    "O": "const O: any = {}; for (let i = 0; i < ITEMS; i++) O['key' + i] = i;",
    "Q": "const Q: any = {}; for (let i = 0; i < ITEMS; i++) Q[i * 3 + 1] = i;",
    "M": "const M = new Map<any, any>(); for (let i = 0; i < ITEMS; i++) M.set('key' + i, i); M.set(T, 1);",
    "Y": "const Y = T.slice(0, 5) + T.slice(5);",
    "E": "const E = new Set<any>(); for (let i = 0; i < ITEMS; i++) E.add('key' + i); E.add(T);",
    "G": "const G = new Set<any>(); for (let i = 0; i < ITEMS; i++) G.add(i);",
    "Base": "class Base { one = 1; two = 2; get g() { return this.one; } set g(v) { this.one = v; }"
            " hop() { return 1; } static s = 1; }",
    "Near": "class Near extends Base { three = 3; hop() { return super.hop() + super.g; } }",
    "Far": "class Far extends Near { four = [1]; }",
    "chain": "let chain: any = { deep: 1 }; for (let i = 0; i < ITEMS; i++) chain = Object.create(chain);",
    "near": "const near = new Near();",
    "far": "const far = new Far();",
    "bound": "const bound = Math.max.bind(null, 1, 2, 3);",
    "words": "const words: any = { toString() { return T; }, valueOf() { return 3; } };",
    "add": "const add = (a = 1, b = 2, ...c: any[]) => a + b + c.length;",
    "s": "let s: any = '';",
    "Z": "const Z = [" + ", ".join(map(str, range(64))) + "];",
    "F": "const F = (x: number) => x * 2 + 1;",
    "o": "let o: any = {};",
    "l": "let l: any[] = [];",
    "b": "let b = 1.234567890123;",
    "k": "let k = 0;",
}
# tens of letters, items: from the longest the memory might hold down to the first that it does
LONGEST = [(1600, 1900), (1300, 1500), (800, 1000), (600, 700), (400, 480), (300, 340), (200, 230), (150, 160),
           (100, 110),
           (60, 70), (30, 40), (15, 20)]
TABLES, TABLE_ITEMS, LIST_ITEMS = set("OQMEG"), 480, 1900
SETTINGS = {"long": LONGEST, "middling": [(200, 230), (100, 110), (60, 70), (15, 20)], "short": [(1, 8)]}

LOOPS = """
String(b * 1e300 / 3)
String(1e-300 / 3)
String(b / 3)
String(5e-324)
String(k++)
String(0.5)
'' + 1e21 / 3
`${b / 7}`
`${k}:${b / 3}`
(b * 1e300).toFixed(3)
(b / 3).toFixed(20)
(b / 3).toFixed(100)
(1e20 / 3).toFixed(5)
(k++).toFixed(0)
(b / 3).toString(2)
(b * 1e28).toString(2)
(b * 1e300).toString(7)
Number(N)
Number(W)
Number('0x' + 'f'.repeat(9))
Number('123.456e-300')
Number('0.' + N)
parseFloat(N)
parseInt(N, 7)
parseInt(W)
+T
+N + 1
N * 2
T < U
T <= V
T === U
T === V
T == V
T != U
U in O
T in O
M.has(U)
M.get(Y)
E.has(Y)
E.has(U)
O[U]
O[V]
O[V] = 1
T.indexOf('zz')
T.indexOf('j!')
A.indexOf(B)
A.lastIndexOf(B)
A.includes(B)
A.split(B)
T.lastIndexOf('zz')
T.includes('abcdefghijj')
T.startsWith(V)
T.endsWith(V)
T.slice(1)
T.slice(-3)
T.substring(1, 1e9)
T.substr(2)
T.charAt(3)
T[5]
T.at(-1)
T.charCodeAt(2)
T.codePointAt(2)
W.trim()
W.trimStart()
W.trimEnd()
T.toUpperCase()
T.toLowerCase()
T.repeat(2)
'ab'.repeat(300)
T.split('')
T.split('a')
T.split('j').join('J')
T.concat(T, 1)
T + 1
s = s.length > 900 ? '' : s + 'x'
T.replace('i', 'I')
T.replace('zz', 'I')
T.replaceAll('a', 'bb')
T.padStart(300, 'ab')
T.padEnd(300)
String.fromCharCode(65, 66, 67)
String.fromCharCode(...L)
[...T]
for (const c of T) k += 1
for (const i of L) k += 1
for (const i in L) k += 1
for (const i in O) k += 1
for (const [i, j] of M) k += 1
for (const i of E) k += 1
L.join('')
R.join(',')
X.join('-')
D.join()
String(L)
String(D)
'' + X
L.indexOf(-1)
L.indexOf('x')
L.lastIndexOf(-1)
L.includes(NaN)
X.indexOf('key')
X.includes(U)
P.indexOf([1, 2])
L.slice()
L.slice(1, -1)
L.concat(L)
L.concat(1, [2], 3)
[...L]
[...L, ...L]
[...M]
[...E]
[0, ...R]
L.reverse()
L.fill(k++)
L.at(-1)
l.push(1), l.length > 90 ? l = [] : 0
l.push(1, 2, 3), l.pop(), l.shift(), l.length > 90 ? l.length = 0 : 0
l.unshift(1), l.length > 90 ? l = [] : 0
l.push(...L), l.length > 300 ? l = [] : 0
L.splice(1, 1, k), L.splice(1, 0), L.length
L.splice(0, 0, 1), L.shift()
L.length = L.length
l = new Array(100)
l = Array(100).fill(0)
Array.of(1, 2, 3)
Array.from(L)
Array.from({ length: 30 })
Array.isArray(L)
L.keys()
L.entries()
L.values()
L.map(x => x)
L.filter(x => x % 2)
L.reduce((a, x) => a + x, 0)
L.reduceRight((a, x) => a + x, 0)
L.forEach(x => { k += x; })
L.some(x => x < 0)
L.every(x => x >= 0)
L.find(x => x < 0)
L.findIndex(x => x < 0)
L.findLast(x => x < 0)
L.findLastIndex(x => x < 0)
P.flat()
D.flat(3)
L.flatMap(x => [x, x])
X.slice().sort()
R.slice().sort((x, y) => y - x)
X.toSorted()
O['key' + k++ % 60]
O['key' + k++ % 60] = 1
O['none' + k++]
O.key5
O.none
O.key5 = 1
Q[k++]
Q[k++ % 9 * 3 + 1] = k
'key5' in O
'none' in O
k in Q
delete O.none
delete O['key' + k++], O['key' + k] = 1
{ ...O }
{ ...O, a: 1 }
{ ...L }
{ ...T }
{ a: k, b: 2, c: 'x', [k]: 3, d() { return 1; } }
Object.assign({}, O)
Object.assign(o, { a: 1 })
Object.keys(O)
Object.values(O)
Object.entries(O)
Object.keys(Q)
Object.entries(Q)
Object.keys(L)
Object.hasOwn(O, 'none')
O.hasOwnProperty('none')
Object.freeze(o)
Object.create(O)
Object.getPrototypeOf(far)
Object.getPrototypeOf(chain)
o['f' + k++] = 1, k % 90 ? 0 : o = {}
o = { p: o }
o = [o]
chain.deep
chain.none
chain instanceof Base
chain.none = 1
'none' in chain
M.get('key' + k++ % 60)
M.get(k)
M.set('key' + k++ % 60, 1)
M.set(k++, 1), M.size > 90 ? M.clear() : 0
M.delete('key5'), M.set('key5', 1)
E.add(k++), E.size > 90 ? E.clear() : 0
G.has(-1)
G.has(k++ % 60)
new Map(M)
new Set(L)
new Set(E)
new Map(P)
new Map([[1, 2]])
M.forEach((v, i) => { k += v; })
M.keys()
[...M.entries()]
new Base()
new Near().hop()
new Far()
near.hop()
near.g
near.g = 3
far instanceof Base
far instanceof Map
class Now { a = 1; m() {} static z = 2; }; new Now().m()
class Then extends Near { a = 1; constructor() { super(); } }; new Then()
add()
add(1, 2, 3, 4, 5)
add(...L)
add.call(null, 1, 2)
add.apply(null, L)
add.bind(null, 1)()
bound(5)
bound(...L)
Math.max(...L)
Math.min(...R)
Math.max(1, 2, 3, 4, 5, 6)
Math.hypot(...L)
[].concat(...P)
(() => { const [a, b, ...c] = L; return c; })()
(([a, b]: any) => a)(L)
(({ a, ...c }: any) => c)(O)
((x: any) => { const { key5, ...c } = O; return c; })(1)
(() => { let c = k; return () => c++; })()()
(function (...a: any[]) { return arguments.length; })(...L)
(function f(n: number): number { return n ? f(n - 1) : 0; })(40)
words + 1
words * 2
`${words}`
words < 2
String(words)
Math.sin(words as any)
Math.sin(b)
Math.exp(b) + Math.log(b)
Math.pow(b, 3.5)
b ** 2147483647
1.0000001 ** 2147483647
1e300 % 1e-300
b * 1e300 % 3
-1e300 % 1e-300
Math.tan(1e300)
Math.sin(1e300)
Math.atan2(b, 2)
Math.tanh(b) + Math.asin(0.5) + Math.log10(b)
Math.random()
Math.hypot(1, 2, 3, 4)
Math.imul(1e300, 3)
1e300 | 0
b << 3 ^ 5
typeof O
typeof T === 'string'
L.length
O == L
O === L
k++
k = -k
k ? 1 : 2
O ?? 1
O?.key5?.none
[k, k + 1, k + 2]
[1, 2, 3][k++ % 3]
switch (T) { case U: k++; case V: k += 2; }
switch (k++ % 9) { case 1: k++; break; case 7: k += 2; }
try { throw k; } catch (e) { k++; }
try { (null as any).x; } catch (e) { k++; }
try { (O as any).none(); } catch (e) { k++; }
try { (undefined as any)[T]; } catch (e) { k++; }
try { new (O as any)(); } catch (e) { k++; }
try { throw new Error(T); } catch (e) { s = String(e); }
try { throw new TypeError(); } catch { } finally { k++; }
(() => { try { return 1; } finally { k++; } })()
(() => { try { (function f(n: number) { if (!n) throw 1; f(n - 1); })(30); } catch { } })()
new Error(T).message
Promise.resolve(1)
Promise.resolve(1).then(x => x)
Promise.reject(1).catch(() => 0)
new Promise(y => y(1))
(async () => 1)()
(async () => { await 1; })()
Promise.all([1, 2, 3])
Promise.race([1, 2])
Promise.allSettled([1])
queueMicrotask(() => { k++; })
setTimeout(() => { }, 1000)
clearTimeout(setTimeout(() => { }, 1000))
clearTimeout(k++)
audio.samples()
[...audio.samples()]
audio.samples().indexOf(5)
audio.samples().slice()
audio.samples().join()
Math.max(...audio.samples())
for (const x of audio.samples()) k += x
audio.level + clock.beats
clock.wait(1)
performance.now()
console.log(T, L)
isNaN(b) || isFinite(b) || Number.isInteger(b)
JOBS
TIMERS
CALLS
""".strip().splitlines()
# .. at level 1: all is numbers
PLAIN = """
k++
b % 3
1e300 % 1e-300
-1e300 % 1e-300
b ** 2147483647
b ** 0.5
Math.tan(1e300)
Math.sin(b) + Math.cos(b)
Math.exp(b) + Math.log(b) + Math.log2(b) + Math.log10(b)
Math.tanh(b) + Math.asin(0.5) + Math.acos(0.5) + Math.atan(b)
Math.atan2(b, 2)
Math.hypot(1, 2, 3, 4)
Math.max(1, 2, 3, 4) + Math.min(b, 1, 2)
Math.round(b) + Math.floor(b) + Math.sign(b) + Math.fround(b) + Math.trunc(b)
Math.random()
1e300 | 0
1e300 << 3 ^ b >>> 2
Math.imul(1e300, 3)
[1, 2, 3][k++ % 3]
Z[k++ % 64]
Z[99]
Z[k++ % 64] = k
F(k)
(() => { const z = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]; return z[3]; })()
audio.samples()[k++ % 128]
audio.level + clock.beats
""".strip().splitlines()
WHOLE = {
    "JOBS": """const again = () => { queueMicrotask(again); };
export default () => { queueMicrotask(again); return 1; };""",
    "TIMERS": """const again = () => { setTimeout(again, 0); setTimeout(again, 0); };
export default () => { for (let i = 0; i < 9; i++) again(); return 1; };""",
    "CALLS": """const f = (n: number): number => f(n + 1) + 1;
export default () => { let k = 0; while (k < 1e9) try { f(1); } catch { } return 1; };""",
}
CALLS_OF_WHOLE = 12
ENDINGS = ("SC_E_LONG", "SC_E_MEMORY", "SC_E_CALLS", "SC_E_PLACE")
STATEMENTS = ("for ", "switch", "try", "class", "delete")


def values_of(text, above=()):
    """the names of the declarations that `text` needs, each after those it needs itself"""
    names = []
    for name in re.findall(r"(?:(?<=\.\.\.)|(?<![.\w']))[A-Za-z]\w*", text):
        if name in VALUES and name not in above:
            names += values_of(VALUES[name], (*above, name)) + [name]
    return list(dict.fromkeys(names))


def line_of(loop):
    """the statement that runs again and again"""
    is_statement = loop.startswith(STATEMENTS) or re.match(r"[\w.$]+(\[.*?\])? = |[lMEL]\.\w+\(.*\), ", loop)
    return loop if is_statement else f"s = ({loop})"


def script(loop, tens, items):
    """a script whose function runs `loop` for ever"""
    if loop in WHOLE:
        return WHOLE[loop]
    values = "\n".join(VALUES[name] for name in values_of(line_of(loop) + " k"))
    if loop in PLAIN:
        values = values.replace(VALUES["s"], "let s = 0;")
    values = values.replace("TENS", str(tens)).replace("ITEMS", str(items))
    return f"{values}\nexport default (audio, clock) => {{ while (k < 1e9) {{ {line_of(loop)}; }} return 1; }};\n"


def load_longest(rig, loop, setting, known):
    """the script with the setting's first sizes that its memory holds -> the sizes, what was refused.
    known: which these are, by the values that are made"""
    refused, values = "", (setting, *values_of(line_of(loop)))
    most_items = TABLE_ITEMS if TABLES & set(values) else LIST_ITEMS
    possible = [sizes for sizes in SETTINGS[setting] if sizes[1] <= most_items]
    for sizes in possible if values not in known else [known[values]]:
        refused = rig.load(script(loop, *sizes))
        if not refused:
            known[values] = sizes
            return sizes, ""
    return None, refused


def measure(rig, loop, setting, known):
    """-> instructions of one call, how it ended, with which sizes; or what was refused"""
    sizes, refused = load_longest(rig, loop, setting, known)
    if refused:
        return 0, refused, sizes
    counts, answers = [], []
    for k in range(CALLS_OF_WHOLE if loop in WHOLE else 1):
        counts.append(rig.cost(lambda: answers.append(rig.call(**quarter(k + 1)))))
    return max(counts), answers[-1], sizes


def rows_of(loop):
    """the loop with each setting -> [(instructions, loop, setting, sizes, how it ended, level)]"""
    global rig
    rig = rig or Rig()
    has_sizes, rows = script(loop, 1, 1) != script(loop, 2, 2), []
    for setting in SETTINGS if has_sizes else ["short"]:
        count, ended, sizes = measure(rig, loop, setting, known)
        rows.append((count, loop, setting, sizes, ended, f"level {rig.level}"))
    return rows


def main():
    only = "".join(sys.argv[1:]).replace("-v", "")
    with Pool(AT_ONCE) as pool:
        rows = sum(pool.map(rows_of, [loop for loop in LOOPS + PLAIN if only in loop], chunksize=4), [])
    rows.sort(key=lambda row: -row[0])
    if "-v" in sys.argv:
        print(*rows, sep="\n")
    wrong = [row[1:] for row in rows if row[4] not in ENDINGS and row[1] not in WHOLE]
    over = [row for row in rows if row[0] > MOST]
    check(f"{len(LOOPS) + len(PLAIN)} endless loops, on short and on long values: each of them ends", not wrong,
          wrong[:20])
    check(f"  in {MOST:,} instructions at most", rows and not over, over[:12])
    print(f"       the longest: {rows[:1]}")
    done()


if __name__ == "__main__":
    main()
