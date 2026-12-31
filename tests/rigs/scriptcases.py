"""The scripts test_script_*.py read, with the values a JavaScript engine gave once for the same text (data only).
NUMBERS: level 1's, (text, values): the function's own lines or a whole file; called with scriptrig.world(0), (1), (5), (8); one value:
the same in all four.
LONG_LFO: the script that comes with the release and the file it imports; its values at beats k * 0.61 - 2.
FULL: level 2's, (name, text, values): called with scriptrig.quarter(0), quarter(1) .. ; a text at the end: how it stops there.
TYPES: a file with every form of type, the file it imports, and both as they are without their types.
BAD: what is refused, and the words; STOPPED: what runs until it is stopped, and the words, or the number it gives (its beats: 1.5).
In those two, @D stands for "export default (audio, clock) => "."""
import math

INF, NAN = math.inf, math.nan
NUMBERS = [
    ('let a = 1; const b = a++ + ++a; return b * 10 + a;',
     [43]),
    ('let x = 3; const f = () => { x = 10; return 1 }; return x + f();',
     [4]),
    ('let x = 3; const f = () => { x = 10; return 1 }; return x * 2 + f() * x;',
     [16]),
    ('let i = 5; const f = (n) => n * 2; return f(i++) + i;',
     [16]),
    ('let i = 5; const a = [1, 2, 3, 4, 5, 6, 7, 8]; return a[i++] * 100 + a[i] * 10 + a[--i];',
     [676]),
    ('const a = [1, 2, 3]; a[1] += 5; a[2] *= a[1]; a[0]--; return a[0] * 100 + a[1] * 10 + a[2];',
     [91]),
    ('let s = 0; for (let i = 0; i < 10; i++) { if (i === 3) continue; if (i > 7) break; s += i; } return s;',
     [25]),
    ('let s = 0; for (const x of [1, 2, 3, 4]) { if (x % 2) continue; s += x; } return s;',
     [6]),
    ('let s = 0, k = 0; do { k++; if (k == 4) continue; s += k; } while (k < 9); return s;',
     [41]),
    ('let s = 0, k = 9; while (k-- > 2) { if (k === 5) continue; s = s * 2 + k; } return s;',
     [440]),
    ('const f = (n) => { switch (n) { case 1: return 10; case 2: case 3: return 20; default: return 30; case 7: return 70 } };\nreturn f(1) + f(2) * 2 + f(3) * 3 + f(4) * 4 + f(7) * 5;',
     [580]),
    ('let r = 0; const n = Math.floor(clock.beats + 1) % 5; switch (n) { case 0: r += 1; case 1: r += 10; break; default: r += 100; case 3: r += 1000; break; case 4: r = 7 } return r;',
     [11, 11, 1100, 7]),
    ('enum Way { Up, Down = 5, Side } const w = Way.Side; return w * 10 + Way.Down + Way.Up;',
     [65]),
    ('const o = { a: 1, b: 2 }; const { a, b: z = 9 } = o; return a * 10 + z;',
     [12]),
    ('const [p, , q] = [1, 2, 3]; return p * 10 + q;',
     [13]),
    ('const { beats, tempo } = clock; const { level } = audio; return beats + tempo + level;',
     [119, 121.378471, 127.643924, 132.285358]),
    ('return (1e30 | 0) + (5.7 | 0) + (-5.7 | 0) + (4294967297 | 0);',
     [1]),
    ('return (4294967295 | 0) * 3 + (2 ** 31 | 0) + (~5) + (5 ^ 3) + (6 & 3);',
     [-2.14748365e+09]),
    ('return (-1 >>> 0) / 3 + (-8 >> 1) + (1 << 31) + (-8 >>> 28);',
     [-715827872]),
    ('return 7 % -3 + -7 % 3 + 5.5 % 2 + -0.5 % 1;',
     [1]),
    ('return (1e17 % 3) + (0.3 % 0.1) + 10 % 0.7;',
     [1.3]),
    ('return 1 / 0;',
     [INF]),
    ('return -1 / 0;',
     [-INF]),
    ('return 0 / 0;',
     [NAN]),
    ('return 2 ** 3 ** 2 + (-2) ** 3 + 2 ** 0.5 + 2 ** -1;',
     [505.914214]),
    ('return Math.max(1, 2, 3) + Math.min(4, 5, -6) + Math.max(clock.beats, 0) + Math.min(clock.beats) + Math.hypot(3, 4);',
     [1, 1.537, 5.37, 8.592]),
    ('return Math.sin(clock.beats) + Math.cos(clock.beats) + Math.tan(clock.beats) + Math.atan(clock.beats) + Math.atan2(clock.beats, -1);',
     [-5.00016906, -3.19270104, -4.69706184, 2.15534155]),
    ('return Math.exp(clock.beats) + Math.tanh(clock.beats);',
     [-0.393714715, 0.196866496, 6.32595831, 28.0016661]),
    ('return Math.log(clock.beats + 2) + Math.log2(clock.beats + 2) + Math.log10(clock.beats + 2) + Math.sqrt(clock.beats + 2);',
     [1, 2.47638154, 5.67200802, 7.0971069]),
    ('return Math.round(clock.beats * 3) + Math.floor(clock.beats) * 10 + Math.ceil(clock.beats) * 100 + Math.trunc(clock.beats) * 1000 + Math.sign(clock.beats) * 10000 + Math.abs(clock.beats);',
     [-11112, -10010.537, 11216.685, 13443.296]),
    ('return Math.asin(clock.beats / 6) + Math.acos(clock.beats / 6) + Math.pow(1.5, clock.beats) + Math.imul(123456789, 987654321);',
     [-67153016.8, -67153016.6, -67153015.4, -67153013.6]),
    ('return clock.beats > 1 ? clock.beats > 3 ? 1 : 2 : clock.beats < 0 ? 3 : 4;',
     [3, 3, 2, 1]),
    ('return clock.beats > 1 && clock.beats < 3;',
     [0, 0, 1, 0]),
    ('return clock.beats > 1 && clock.beats < 3 || clock.beats > 4;',
     [0, 0, 1, 0]),
    ('return clock.beats && clock.beats - 2 || 77;',
     [-3, -2.463, -0.315, 1.296]),
    ('return (clock.beats > 1 && 5) + (clock.beats < 1 || 9);',
     [1, 1, 14, 14]),
    ('return !(clock.beats > 1) + !clock.playing * 10 + !!clock.beats * 100;',
     [111, 101, 100, 110]),
    ('if (!(clock.beats > 1 && clock.beats < 3) && clock.playing) return 1; else if (clock.beats < 0 || clock.beats > 4) return 2; else return 3;',
     [2, 1, 3, 3]),
    ('let x = 0; if (clock.beats > 1) x = 1; else x = 2; return x;',
     [2, 2, 1, 1]),
    ('const xs = [3, 1, 2]; return xs.map((x, i) => x * 10 + i).reduce((s, x) => s * 100 + x, 0);',
     [301122]),
    ('const xs = [3, 1, 2]; let s = 0; xs.forEach((x, i) => { if (x == 1) return; s += x * (i + 1); }); return s;',
     [9]),
    ('const xs = [3, 1, 2]; return xs.some(x => x > 2) * 10 + xs.every(x => x > 1) + xs.length * 100;',
     [310]),
    ('const xs = [3, 1, 2]; return xs.reduce((a, b) => Math.max(a, b));',
     [3]),
    ('const xs = [3, 1, 2]; return xs.reduce((a, b, i) => { if (i == 1) return a * 2; return a + b; }, 1);',
     [10]),
    ('const xs = new Array(5).fill(2); xs[2] = clock.beats; return xs.reduce((a, b) => a + b, 0);',
     [7, 7.537, 9.685, 11.296]),
    ('const xs = Array(4).fill(0).map((_, i) => i * i); return xs[3] + xs[2];',
     [13]),
    ('const m = [[1, 2], [3, 4], [5, 6]]; let s = 0; for (const r of m) for (const v of r) s = s * 3 + v; return s + m[1][0] * 1000 + m[2].length * 10000;',
     [23543]),
    ('const m = [[1, 2], [3, 4]]; m[1][0] += 5; const i = 1; return m[i][0] + m[0][i];',
     [10]),
    ('let e = 0;\nexport default (audio, clock) => { e += 0.5 * (audio.level - e); return e; }',
     [0, 0.420735492, 0.689829884, 0.839594065]),
    ('const hist = [0, 0, 0, 0]; let w = 0;\nexport default (audio, clock) => { hist[w] = clock.beats; w = (w + 1) % hist.length; return hist.reduce((a, b) => a + b, 0); }',
     [-1, -1.463, 0.222, 3.518]),
    ('export default (audio, clock) => { const xs = [1, 2, 3]; xs[0] += 1; xs[1] *= xs[0]; return xs[0] * 10 + xs[1]; }',
     [24]),
    ('const mk = (k) => [k, k * 2, k * 3];\nexport default (audio, clock) => { const a = mk(1), b = mk(10); return a[1] * 100 + b[1]; }',
     [220]),
    ('const sum = (xs) => xs.reduce((a, b) => a + b, 0); const A = [1, 2, 3], B = [10, 20];\nexport default (audio, clock) => sum(A) * 100 + sum(B) + sum([1, clock.beats]);',
     [630, 630.537, 632.685, 634.296]),
    ('const f = (x, y = 3, z?) => x * 100 + y * 10 + (z === undefined ? 1 : z);\nexport default (a, c) => f(1) + f(1, 2) + f(1, 2, 5);',
     [377]),
    ('export default lfo;\nfunction lfo(audio, clock) { return tri(clock.beats) }\nfunction tri(x: number): number { const p = x - Math.floor(x); return p < 0.5 ? p * 2 : 2 - p * 2 }',
     [0, 0.926, 0.63, 0.592]),
    ({'s.ts': 'import tri, { sq as square, PI2, type Q } from "./lib/w"; import * as w from "./lib/w.ts";\nimport type { Z } from "./lib/w";\nexport default (audio, clock) => tri(clock.beats) + square(clock.beats) * 10 + w.sq(clock.beats + 0.5) * 100 + PI2;', 'lib/w.ts': 'import { half } from "../m.js";\nexport type Q = number; export interface Z { a: number }\nexport const PI2 = 2 * Math.PI;\nexport default function tri(x: number) { const p = x - Math.floor(x); return p < half ? p * 2 : 2 - p * 2 }\nconst sq = (x: number) => (x - Math.floor(x) < half ? 1 : -1);\nexport { sq };', 'm.js': 'export const half = 0.5'},
     [-83.7168147, 97.2091853, 96.9131853, -83.1248147]),
    ('export default (audio, clock) => audio.points(16).reduce((a, x) => Math.max(a, Math.abs(x)), 0) + audio.samples()[5] + audio.samples().length;',
     [128.7395, 128.995593, 128.147225, 128.894547]),
    ('let x = 5; { let x = 6; x++; } return x;',
     [5]),
    ('let a = 1, b = 2; [a, b].length; const t = a; a = b; b = t; return a * 10 + b;',
     [21]),
    ('let s = 0; for (let i = 0, j = 10; i < j; i++, j--) s += i * j; return s;',
     [70]),
    ('let s = 0; for (let i = 10; i >= 0; i -= 3) s = s * 10 + i; return s;',
     [10741]),
    ('let x; x ??= 5; x ||= 6; x &&= 7; let y = 0; y ||= 3; let z = null; return x * 100 + y * 10 + (z ?? 4);',
     [734]),
    ('const g = 0x1F + 0b101 + 0o17 + 1_000 + 1.5e2 + .5 + 5.; return g;',
     [1206.5]),
    ('return 0.1 + 0.2 + 1e21 + 123456789012345678;',
     [1.00012346e+21]),
    ('return 1.7e300 * 1e-300 + 5e-300 * 1e300;',
     [6.7]),
    ('const f = (n: number): number => { let r = 0; for (let i = 0; i < n; i++) { for (let j = 0; j < 3; j++) { if (j == 1) continue; if (i == 2) break; r += i * j + 1; } } return r; }; return f(4);',
     [14]),
    ('let k = 0; while (true) { k++; if (k > 20) break; } return k;',
     [21]),
    ('let k = 0; for (;;) { if (++k >= 7) break } return k;',
     [7]),
    ('const a = [1, 2, 3]; let i = 0; a[i++] = i * 10; return a[0] + i;',
     [11]),
    ('const a = [1, 2, 3]; let i = 0; a[i] = i = 2; return a[0] * 10 + a[2] + i;',
     [25]),
    ('let a = 1; let b = (a = 5) + a; return b;',
     [10]),
    ('let a = 2; return a + (a = 7) * a;',
     [51]),
    ('let a = 2; return a * a++ + a;',
     [7]),
    ('let a = 2; a += a++ + a; return a;',
     [7]),
    ('let x = 1; const f = (v) => { x += v; return x }; return f(1) + f(2) * f(3) - f(4);',
     [19]),
    ('const f = (a, b) => a * 10 + b; return f(f(1, 2), f(3, f(4, 5)));',
     [195]),
    ('const clamp = (x, a, b) => Math.min(Math.max(x, a), b); return clamp(clock.beats, clamp(clock.beats - 1, 0, 1), 3);',
     [0, 0, 1.685, 3]),
    ('const o = { f: (x) => x * 2, k: 3 }; return o.f(o.k) + o.f(1);',
     [8]),
    ('const c = clock; return c.beats * 2;',
     [-2, -0.926, 3.37, 6.592]),
    ('let v = 0; if (clock.beats > 0) { v = 1 } else if (clock.beats > -0.5) { v = 2 } else { v = 3 } return v',
     [3, 2, 1, 1]),
    ('return ((((clock.beats))));',
     [-1, -0.463, 1.685, 3.296]),
    ('const a = [5, 6, 7]; return a[3] === undefined ? 1 : 0;',
     [1]),
    ('const a = [5, 6, 7]; return a[-1] ?? 9;',
     [9]),
    ('let i = 0; let s = 0; for (i = 0; i < 5; ++i) s += i; return s + i;',
     [15]),
    ('let a = 3; const b = (-a) ** 2 + -(a ** 2); return b;',
     [0]),
    ('const a = clock.beats > 1 ? [1, 2] : [3, 4, 5]; return a[1] * a.length;',
     [12, 12, 4, 4]),
    ('type A = { x: number; y?: string | null }; interface B extends A { z(a: number): void } declare const zz: number;\nexport default (audio: any, clock: { beats: number }): number => { let q: Array<number> = [1, 2]; const w: (a: number) => number = (a) => a + 1; return w(q[1]!) }',
     [3]),
    ('export const a = 1, b = 2; let c = 0\nexport default (audio, clock) => { c = c + a + b; return c }',
     [3, 6, 9, 12]),
    ('const N = 4; const t: number[] = []; const p = new Array(N); for (let i = 0; i < N; i++) p[i] = Math.sin(i);\nexport default (audio, clock) => p[Math.floor(Math.abs(clock.beats)) % N];',
     [0.841470985, 0, 0.841470985, 0.141120008]),
    ('let x = 0; x = clock.beats > 0 && 3; return +x;',
     [0, 0, 3, 3]),
    ('let r = 0; for (let i = 0; i < 3; i++) { const t = [i, i + 1]; t[0] += 1; r = r * 10 + t[0] + t[1]; } return r;',
     [246]),
    ('let ph = 0;\nexport default function (audio, clock) { ph += 0.013; if (ph > 1) ph -= 1; const x = ph * 2 - 1; return x * (1 - Math.abs(x)) * 2 + 0.5 }',
     [0.449352, 0.401408, 0.356168, 0.313632]),
    ('const f = (x) => { if (x > 1) return 5; }; return f(clock.beats) ?? 3;',
     [3, 3, 5, 5]),
    ('const f = (x) => { if (x < 1) return; return 5 }; return f(clock.beats) ?? 3;',
     [3, 3, 5, 5]),
    ('const a = 1\nconst b = 2\nconst c = a\n+ b\nreturn c',
     [3]),
    ('let a = 1\nlet b = a\n++a\nreturn a * 10 + b',
     [21]),
    ('let a = 5; const f = () => a * 2; const x = f(); a = 6; return x + f();',
     [22]),
    ('let q = 0; const g = () => { q = q + 1; return q }; const h = () => g() + g(); return h() * 10 + g();',
     [33]),
    ('let a = 1, b = 2; const swap = () => { const t = a; a = b; b = t }; swap(); return a * 10 + b;',
     [21]),
    ('return (1e17 % 3) + ((2 ** 50 * 2 ** 50 * 2 ** 50 * 2 ** 50 * 1e22) % 7) * 10 + (1e20 % 1234.5) / 1000 + (-1e22 % 10.5);',
     [17.1435]),
    ('let last = null; const a = last === null ? 1 : 2; last = 0; return a * 10 + (last === null ? 1 : 2) + (last !== undefined ? 100 : 200);',
     [112]),
    ('const f = (x?) => x != null; return f() * 10 + f(3) + (undefined == null) * 100;',
     [101]),
]
LONG_LFO = {"strange-lfo.ts": """// STRANGE LFO: irregular, never quite the same, and always on the beat.
//
// Each bar is cut into uneven pieces (3 + 5 + 2 + 4 + 2 sixteenths). In every piece the curve
// travels to a new random height, each time in another way: smooth, snappy, late or with a bounce.
// Now and then a piece trembles. Over all this, a slow breath of 7 beats, so that the bars
// do not line up. It uses the clock only: the curve can be made ahead, it does not listen to the pad.

import { noise, travel, clamp } from "./shapes";

type Clock = { beats: number };

// ---- play with these
const PIECES: number[] = [3, 5, 2, 4, 2];   // sixteenths; any lengths, any number of them
const SEED = 7;                             // another number, another LFO
const TREMBLE = 0.25;                       // how many pieces tremble: 0 none, 1 all
const DEPTH = 0.35;                         // how much they do
const BREATH = 7;                           // beats

const LENGTH = PIECES.reduce((sum, p) => sum + p, 0);

// where the curve arrives at the end of piece n: low, then high, by a random amount
function height(n: number): number {
  const side = n % 2 === 0 ? 1 : -1;
  return side * (0.25 + 0.75 * noise(n, SEED));
}

export default function (audio: unknown, clock: Clock): number {
  const step = clock.beats * 4;
  const round = Math.floor(step / LENGTH);

  // which piece are we in, and how far (0 to 1)
  let at = step - round * LENGTH;
  let k = 0;
  while (k < PIECES.length - 1 && at >= PIECES[k]) {
    at -= PIECES[k];
    k++;
  }
  const n = round * PIECES.length + k;
  const x = clamp(at / PIECES[k], 0, 1);

  // from the last height to the next, in this piece's own way
  const way = Math.floor(noise(n, SEED + 1) * 4);
  const from = height(n - 1);
  let value = from + (height(n) - from) * travel(x, way);

  // a piece that trembles: 3 to 6 waves that swell and fade inside it
  if (noise(n, SEED + 2) < TREMBLE) {
    const waves = 3 + Math.floor(noise(n, SEED + 3) * 4);
    value += Math.sin(x * waves * 2 * Math.PI) * Math.sin(x * Math.PI) * DEPTH;
  }

  const breath = 0.75 + 0.25 * Math.sin((clock.beats / BREATH) * 2 * Math.PI);
  return clamp(value * breath, -1, 1);
}
""",
"shapes.ts": """// Small tools for scripts, to import: import { noise, travel, clamp } from "./shapes";

export const clamp = (v: number, low: number, high: number): number =>
  v < low ? low : v > high ? high : v;

// a random number, 0 to 1, always the same for the same n and seed (small whole numbers only:
// exact on the Blackbox as on a computer)
export function noise(n: number, seed: number): number {
  let r = (((n + seed * 131) % 997) + 997) % 997;
  for (let i = 0; i < 3; i++) {
    r = (r * r + 71 * r + 389) % 997;
    r = (r * 577 + 13 * (((n % 89) + 89) % 89)) % 997;
  }
  return r / 997;
}

// from 0 to 1 while x goes from 0 to 1, in one of four ways
export function travel(x: number, way: number): number {
  const y = 1 - x;
  if (way === 0) return x * x * (3 - 2 * x);          // smooth
  if (way === 1) return 1 - y * y * y * y;            // snappy: there almost at once
  if (way === 2) return x * x * x;                    // late: waits, then rushes
  return 1 - 2.7 * y * y * y + 1.7 * y * y;           // a bounce: a little too far, then back
}
"""}
LONG_LFO_VALUES = [
    0.451045708, 0.0264852742, 0.697024589, -0.351442404, 0.307202295, 0.0377953118, -0.645722651, 0.336988814,
    0.450377218, -0.338266913, 0.454728473, -0.0590677777, -0.0861976913, 0.29474962, -0.420208216, 0.155929271,
    -0.643464538, 0.0348503259, -0.0629491931, -0.628906139, -0.0669078932, 0.339313801, -0.235969789,
    0.282493909, -0.342197661, -0.0947696013, 0.466700978, -0.426195774, -0.252373267, 0.704824717, -0.187876094,
    0.114178436, -0.568220441, -0.36481199, -0.0301888974, -0.222570416, 0.471077401, -0.481618268, 0.292053905,
    1]
FULL = [
    ('closures', """\
const make = (step) => { let n = 0; return () => { n += step; return n; }; };
const a = make(1), b = make(10);
export default () => a() + b();
""",
     [11, 22, 33, 44, 55, 66]),
    ('callbacks', """\
const list = [5, 3, 9, 1];
export default (audio, clock) => {
  const i = Math.floor(clock.beats * 4) % 4;
  const s = list.slice().sort((x, y) => x - y);
  return s.map(x => x * 2).filter(x => x > 2).reduce((x, y) => x + y, 0) + s[i];
};
""",
     [35, 37, 39, 43, 35, 37]),
    ('recursion', """\
const fib = (n: number): number => n < 2 ? n : fib(n - 1) + fib(n - 2);
export default (a, clock) => fib(Math.floor(clock.beats * 4) + 3);
""",
     [2, 3, 5, 8, 13, 21]),
    ('objects', """\
const o: any = { a: 1, b: { c: 2 }, 'd e': 3, 7: 4 };
o.f = 5; o['g' + 1] = 6;
const { a, b: { c }, ...rest } = o;
export default () => a + c * 10 + rest.f * 100 + rest['d e'] * 1000 + rest[7] * 10000 + rest.g1 * 100000 + Object.keys(o).length;
""",
     [643527]),
    ('optional', """\
const o: any = { f: null, g: { h: (x) => x + 1 } };
export default () => (o.f?.x ?? 3) + (o.g?.h?.(4) ?? 0) + (o.q?.h(4) ?? 100) + (o.g.z?.() ?? 1000);
""",
     [1108]),
    ('classes', """\
class Shape { static count = 0; name = 'shape'; constructor(public size: number) { Shape.count++; } area() { return 0; } get double() { return this.size * 2; } set double(v) { this.size = v / 2; } }
class Square extends Shape { #k = 2; constructor(s: number) { super(s); this.name = 'square'; } area() { return this.size ** 2 * this.#k + super.area(); } toString() { return `${this.name}:${this.size}`; } }
const s = new Square(3); s.double = 10;
export default () => s.area() + s.double + Shape.count * 1000 + `${s}`.length * 10000 + (s instanceof Shape ? 100000 : 0) + (s instanceof Square ? 200000 : 0);
""",
     [381060]),
    ('trycatch', """\
const f = (x) => { if (x > 2) throw new Error('big ' + x); return x; };
let n = 0;
export default (a, clock) => { let r = 0; try { r = f(clock.beats * 4); } catch (e) { r = -1; n += e.message.length; } finally { n++; } return r * 100 + n; };
""",
     [1, 102, 203, -91, -85, -79]),
    ('finally_return', """\
const f = (x) => { try { if (x < 1) return 1; if (x < 2) throw 5; return 2; } catch (e) { return e * 10; } finally { x = 9; } };
const g = () => { for (let i = 0; i < 5; i++) { try { if (i === 1) continue; if (i === 3) break; } finally { t += i; } } return t; };
let t = 0;
export default (a, clock) => f(clock.beats * 2) * 1000 + g();
""",
     [1006, 1012, 50018, 50024, 2030, 2036]),
    ('text', """\
const names = ['sine', 'saw', 'square'];
export default (a, clock) => { const n = names[Math.floor(clock.beats * 4) % 3]; switch (n) { case 'sine': return 1; case 'saw': return 2; default: return n.length + n.indexOf('u') * 10 + n.toUpperCase().charCodeAt(0) * 100; } };
""",
     [1, 2, 8326, 1, 2, 8326]),
    ('text2', """\
const s = 'Hello, World';
export default () => s.slice(-5).length + s.split(', ').length * 10 + s.indexOf('World') * 100 + (s.includes('lo') ? 1000 : 0) + s.replace('l', 'LL').length * 10000 + Number('12.5') + parseInt('42px') + parseFloat('3.25abc') + s.trim().padStart(20, '*').length * 1e6;
""",
     [20131782.8]),
    ('maps', """\
const m = new Map<string, number>([['a', 1], ['b', 2]]); const st = new Set([1, 2, 2, 3]);
m.set('c', 3).set('a', 10); m.delete('b');
let t = 0; for (const [k, v] of m) t += v * k.charCodeAt(0); for (const x of st) t += x; m.forEach((v, k) => { t += v; });
export default () => t + m.size * 10000 + st.size * 100000 + (m.has('b') ? 1e6 : 0) + m.get('a');
""",
     [321296]),
    ('spread', """\
const f = (a, b = 5, ...c) => a + b * 10 + c.length * 100 + c.reduce((x, y) => x + y, 0) * 1000;
const l = [1, 2, 3, 4];
export default () => f(...l) + f(1) * 1e5 + Math.max(...l) * 1e7 + [...l, ...l].length * 1e8;
""",
     [845107221]),
    ('asyncwait', """\
let n = 0;
async function run(clock) { for (;;) { await clock.wait(1); n++; } }
let started = false;
export default (a, clock) => { if (!started) { started = true; run(clock); } return n; };
""",
     [0, 0, 0, 0, 1, 1]),
    ('asyncmain', """\
export default async (audio, clock) => { const b = clock.beats; await clock.wait(1); return b + 0.5; };
""",
     [NAN, NAN, NAN, NAN, 0.5, 0.5, 0.5, 0.5, 0.5, 1.75, 1.75, 1.75, 1.75, 1.75, 3, 3]),
    ('timers', """\
let n = 0; setInterval(() => n++, 100); const t = setTimeout(() => { n += 100; }, 300); setTimeout(() => clearTimeout(t), 200); setTimeout(() => n += 1000, 500);
export default () => n;
""",
     [0, 1, 2, 3, 1005, 1006, 1007, 1008, 1010, 1011, 1012, 1013, 1015, 1016, 1017, 1018]),
    ('promises', """\
let r = 0;
Promise.resolve(1).then(x => x + 1).then(x => { throw new Error('x' + x); }).catch(e => { r += e.message.length; return 10; }).then(x => r += x).finally(() => r += 100);
Promise.all([1, Promise.resolve(2), new Promise(ok => setTimeout(() => ok(3), 10))]).then(l => r += l.reduce((a, b) => a + b) * 1000);
Promise.race([new Promise(() => {}), Promise.resolve(7)]).then(x => r += x * 10000);
export default () => r;
""",
     [70112, 76112, 76112, 76112, 76112, 76112]),
    ('numbers', """\
const l = [0.1, 1 / 3, 1e21, 1e-7, 123456789012, -0, 100, 0.000001, NaN, Infinity];
const t = l.map(x => String(x)).join('|');
let h = 0; for (let i = 0; i < t.length; i++) h = (h * 31 + t.charCodeAt(i)) | 0;
export default () => h + t.length;
""",
     [-1348028900]),
    ('tofixed', """\
const t = [1.005, 2.5, 0, 123.456, -1.5, 1e20, 0.5, 9.995].map(x => x.toFixed(2) + x.toFixed(0) + x.toString(2).slice(0, 40)).join();
let h = 0; for (const c of t) h = (h * 31 + c.charCodeAt(0)) | 0;
export default () => h + t.length;
""",
     [1617290236]),
    ('lists', """\
const l: number[] = [3, 1, 2]; l.push(4, 5); l.unshift(0); const p = l.pop(), q = l.shift(); l.splice(1, 2, 7, 8, 9); l.reverse();
export default () => l.length + l[0] * 10 + l[1] * 100 + l.indexOf(8) * 1000 + p * 1e4 + q * 1e5 + (l.includes(9) ? 1e6 : 0) + l.join('').length * 1e7 + (l.at(-1) ?? 0) * 1e8;
""",
     [351052945]),
    ('forin', """\
const o = { b: 1, a: 2, 2: 3, 1: 4 }; let t = ''; for (const k in o) t += k; for (const k in [7, 8]) t += k;
let h = 0; for (const c of t) h = (h * 31 + c.charCodeAt(0)) | 0;
export default () => h;
""",
     [1452018721]),
    ('labels', """\
export default () => { let n = 0; outer: for (let i = 0; i < 5; i++) { for (let j = 0; j < 5; j++) { if (j === 3) continue outer; if (i === 3) break outer; n += i * 10 + j; } } return n; };
""",
     [99]),
    ('audio', """\
const rms = (l: number[]) => { let s = 0; for (const x of l) s += x * x; return Math.sqrt(s / l.length); };
export default (audio, clock) => rms(audio.samples()) + audio.level + audio.samples()[3];
""",
     [1.81176051]),
    ('bind', """\
function add(a, b) { return this.k + a * 10 + b * 100; }
const o = { k: 1, add }; const f = add.bind({ k: 2 }, 3);
export default () => o.add(1, 2) + f(4) * 1000 + add.call({ k: 5 }, 6, 7) * 1e6 + add.apply({ k: 1 }, [1, 1]);
""",
     [765432322]),
    ('getset', """\
const o = { v: 1, get x() { return this.v * 2; }, set x(n) { this.v = n; }, m() { return this.x; } };
export default () => { o.x += 1; return o.m() + (delete o.v ? 1 : 0) + ('v' in o ? 100 : 0) + (o.v = 3); };
""",
     [10, 18, 18, 18, 18, 18]),
    ('generics', """\
function first<T>(l: T[], d: T): T { return l.length ? l[0] : d; }
type P = { x: number; y?: string }; interface Q extends P { z(): void }
enum Mode { A, B = 5, C } const enum K { X = 'x', Y = 'y' }
export default () => first<number>([4], 1) + first([] as number[], 7) * 10 + Mode.C * 100 + (Mode[5] === 'B' ? 1000 : 0) + K.X.length * 10000;
""",
     [11674]),
    ('errors1', """\
export default (a, clock) => { if (clock.beats > 0.6) (null as any).foo; return 1; };
""",
     [1, 1, 1, 's.ts line 1: undefined has no foo']),
    ('errors2', """\
const o: any = {}; export default (a, clock) => { if (clock.beats > 0.6) o.run(3); return 1; };
""",
     [1, 1, 1, 's.ts line 1: run is not a function']),
    ('errors3', """\
export default (a, clock) => { if (clock.beats > 0.6) new (5 as any)(); return 1; };
""",
     [1, 1, 1, "s.ts line 1: Number can't be made with new"]),
    ('errors4', """\
export default (a, clock) => { let n = 0; for (const f of [() => (undefined as any).x, () => ({} as any).y.z, () => (3 as any)(), () => { for (const q of 5 as any) n++; }, () => { throw 'text'; }, () => { throw { message: 'm' }; }]) try { f(); } catch (e: any) { n += e instanceof TypeError ? 10 : e.message ? 100 : 1000; } return n; };
""",
     [1140]),
    ('errsub', """\
class MyError extends Error { code: number; constructor(m: string, c = 7) { super(m); this.name = 'MyError'; this.code = c; } }
export default () => { try { throw new MyError('hey', 5); } catch (e) { if (e instanceof MyError && e instanceof Error) return e.code + e.message.length * 10 + `${e}`.length * 100 + e.name.length * 10000; return -1; } };
""",
     [71235]),
    ('nested_try', """\
const f = (n) => { try { try { if (n === 1) throw 'a'; return n; } finally { log += 'f'; } } catch (e) { log += e; throw e + 'b'; } finally { log += 'g'; } };
let log = '';
export default (a, clock) => { let r = 0; for (let i = 0; i < 3; i++) try { r += f(i); } catch (e) { r += e.length * 100; } return r + log.length * 1000; };
""",
     [7202, 14202, 21202, 28202, 35202, 42202]),
    ('loopclosures', """\
const fs = []; for (let i = 0; i < 4; i++) fs.push(() => i * i); const gs = []; for (var j = 0; j < 4; j++) gs.push(() => j); const hs = []; for (const x of [1, 2]) hs.push(() => x);
export default () => fs.reduce((s, f) => s * 10 + f(), 0) + gs.reduce((s, f) => s * 10 + f(), 0) * 10000 + hs[0]() * 1e8;
""",
     [144440149]),
    ('arguments', """\
function f() { let s = 0; for (let i = 0; i < arguments.length; i++) s = s * 10 + arguments[i]; return s; }
export default () => f(1, 2, 3) + f() + f(9);
""",
     [132]),
    ('this_arrow', """\
class A { v = 3; f() { return [1, 2].map(x => x * this.v); } g = () => this.v; static make() { return new this(); } }
const { g } = new A(); export default () => new A().f()[1] + g() * 10 + A.make().v * 100;
""",
     [336]),
    ('hoist', """\
export default () => { return f(2) + g; function f(x) { return x * h(); } var g; g = 1; function h() { return 5; } };
export const q = 1;
""",
     [NAN]),
    ('hoist2', """\
export default () => { var r = f(2); { let r = 9; r++; } return r; function f(x) { return x * h(); } function h() { return 5; } };
""",
     [10]),
    ('switchfall', """\
const f = (x) => { let r = 0; switch (x) { case 0: r += 1; case 1: r += 10; break; default: r += 100; case 2: r += 1000; } return r; };
export default (a, clock) => f(clock.beats * 4);
""",
     [11, 10, 1000, 1100, 1100, 1100]),
    ('comma_ops', """\
export default () => { let a = 1, b = 2; [a, b] = [b, a]; let c = (a++, b--, a + b); c ||= 5; let d = null; d ??= 4; let e = 1; e &&= 7; c **= 2; c <<= 1; c ^= 3; return a * 1000 + b * 100 + c + d + e; };
""",
     [3028]),
    ('destruct', """\
const f = ({ a = 1, b: { c = 2, ...r } = {} as any }, [x, , y = 9, ...z] = [1, 2]) => a + c * 10 + x * 100 + y * 1000 + z.length * 1e4 + Object.keys(r).length * 1e5;
export default () => f({ a: 5, b: { c: 3, d: 1, e: 2 } } as any, [4, 5, 6, 7, 8]) + f({} as any) * 1e6;
""",
     [9121226435]),
    ('template', """\
const t = (n, u) => `${n}${u ? `-${u}` : ''}/${[1, [2, 3]]}`;
export default () => t('ab', 5).length + t(1.5, '').length * 100;
""",
     [910]),
    ('sort_words', """\
const w = ['pear', 'Apple', 'fig', 'apple']; w.sort(); const n = [10, 9, 1, 100]; n.sort(); const m = [10, 9, 1, 100].sort((a, b) => b - a);
export default () => w.join('').charCodeAt(5) + w.indexOf('fig') * 1000 + n[1] * 1e4 + m[0] * 1e7;
""",
     [1000102097]),
    ('from', """\
export default () => Array.from({ length: 5 }, (_, i) => i * i).reduce((a, b) => a + b) + Array.from(new Set([1, 1, 2])).length * 100 + Array.from('abc').length * 1000 + new Array(6).fill(2).length * 1e4 + Array.of(7, 8)[1] * 1e5 + [...Array(3).keys()].length * 1e6;
""",
     [3863230]),
    ('objstatic', """\
const o = Object.freeze({ a: 1, b: 2 }); const p = Object.assign({ z: 0 }, o, { a: 9 }); const q = Object.fromEntries(Object.entries(p).map(([k, v]) => [k + k, v * 2]));
export default () => { let r = 0; try { (o as any).a = 5; } catch (e) { r = 1; } return r + p.a * 10 + q.aa * 1000 + Object.values(q).length * 1e5 + (Object.hasOwn(o, 'a') ? 1e6 : 0) + (o.hasOwnProperty('x') ? 1e7 : 0); };
""",
     [1318091]),
    ('getter_static', """\
class C { static #n = 0; static get n() { return ++C.#n; } static { C.k = 5; } static k: number; get [`x${1}`]() { return 4; } }
export default () => C.n + C.k * 1000 + (new C() as any).x1 * 1e5;
""",
     [NAN]),
    ('super_getter', """\
class A { get v() { return 2; } f() { return 'A'; } } class B extends A { get v() { return super.v * 10; } f() { return super.f() + 'B'; } } class D extends B { f() { return super.f() + 'D'; } }
export default () => new D().v + new D().f().length * 100;
""",
     [320]),
    ('numbers_text', """\
export default () => (+'0x1f') + Number('') + Number(' 12 ') + (isNaN(Number('1a')) ? 1000 : 0) + parseInt('ff', 16) * 1e4 + (0.1 + 0.2).toString().length * 1e7 + (255).toString(16).length * 1e9;
""",
     [2192551043]),
    ('equality', """\
export default () => { const t = [null == undefined, null == 0, '1' == 1, true == 1, NaN != NaN, 'a' < 'b', '10' < '9', 10 < ('9' as any), null >= 0, undefined == 0, [1] === [1], 'ab' === 'a' + 'b']; return t.reduce((s, x) => s * 2 + (x ? 1 : 0), 0); };
""",
     [3049]),
    ('typeof', """\
export default () => [typeof 1, typeof 'a', typeof true, typeof undefined, typeof null, typeof {}, typeof (() => 1), typeof [], typeof Math.sin].join('').length;
""",
     [62]),
    ('asyncerr', """\
const bad = async () => { await null; throw new Error('late'); };
let r = 0; bad().catch(e => { r = e.message.length; });
export default async () => { try { await bad(); } catch (e) { return r + e.message.length * 10; } return 0; };
""",
     [44]),
    ('unhandled', """\
export default (a, clock) => { if (clock.beats > 0.6) Promise.reject(new Error('nobody')); return 1; };
""",
     [1, 1, 1, 's.ts line 1: nobody']),
    ('async_order', """\
let log = ''; const p = async (n) => { log += n; await null; log += n; return n; };
p('a'); p('b').then(() => { log += 'c'; }); log += 'd'; queueMicrotask(() => { log += 'e'; });
export default () => { let h = 0; for (const c of log) h = h * 7 + c.charCodeAt(0) - 96; return h; };
""",
     [161346]),
    ('allsettled', """\
let r = 0; Promise.allSettled([Promise.resolve(1), Promise.reject(2)]).then(l => { for (const x of l) r = r * 10 + (x.status === 'fulfilled' ? (x as any).value : (x as any).reason + 5); });
Promise.any([Promise.reject(1), Promise.resolve(4)]).then(x => { r += x * 100; });
export default () => r;
""",
     [417]),
    ('waitloop', """\
let step = 0; const seq = [0, 0.5, 1, 0.25];
const play = async (clock) => { while (true) { for (const s of seq) { step = s; await clock.wait(0.75); } } };
let on; export default (a, clock) => { on ??= play(clock); return step; };
""",
     [0, 0, 0, 0.5, 0.5, 0.5, 1, 1, 1, 0.25, 0.25, 0.25, 0, 0, 0, 0.5, 0.5, 0.5, 1, 1, 1, 0.25, 0.25, 0.25]),
    ('interval_clear', """\
let n = 0; const id = setInterval(() => { if (++n === 3) clearInterval(id); }, 250);
export default () => n;
""",
     [0, 0, 1, 1, 2, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3]),
    ('bigclosure', """\
const compose = (...fs) => x => fs.reduce((v, f) => f(v), x); const add = a => b => a + b;
export default (a, clock) => compose(add(1), add(2), x => x * 3)(clock.beats);
""",
     [9, 9.75, 10.5, 11.25, 12, 12.75]),
    ('getprops', """\
class V { constructor(public x = 0, public y = 0) {} plus(o: V) { return new V(this.x + o.x, this.y + o.y); } get len() { return Math.hypot(this.x, this.y); } }
let p = new V(); export default () => { p = p.plus(new V(3, 4)); return p.len; };
""",
     [5, 10, 15, 20, 25, 30]),
    ('garbage', """\
export default (a, clock) => { let l = []; for (let i = 0; i < 26; i++) l.push({ i, s: 'n' + i }); return l.filter(o => o.i % 2).map(o => o.s).join(',').length + clock.beats; };
""",
     [46, 46.25, 46.5, 46.75, 47, 47.25, 47.5, 47.75, 48, 48.25, 48.5, 48.75, 49, 49.25, 49.5, 49.75, 50, 50.25, 50.5, 50.75, 51, 51.25, 51.5, 51.75, 52, 52.25, 52.5, 52.75, 53, 53.25, 53.5, 53.75, 54, 54.25, 54.5, 54.75, 55, 55.25, 55.5, 55.75, 56, 56.25, 56.5, 56.75, 57, 57.25, 57.5, 57.75, 58, 58.25, 58.5, 58.75, 59, 59.25, 59.5, 59.75, 60, 60.25, 60.5, 60.75]),
    ('keepall', """\
const all = []; export default (a, clock) => { all.push([clock.beats, { b: clock.beats }]); return all.reduce((s, [x, o]) => s + x + o.b, 0); };
""",
     [0, 0.5, 1.5, 3, 5, 7.5, 10.5, 14, 18, 22.5, 27.5, 33, 39, 45.5, 52.5, 60, 68, 76.5, 85.5, 95, 105, 115.5, 126.5, 138, 150, 162.5, 175.5, 189, 203, 217.5, 232.5, 248, 264, 280.5, 297.5, 315, 333, 351.5, 370.5, 390]),
    ('instanceof', """\
export default () => [[] instanceof Array, {} instanceof Object, new Map() instanceof Map, 5 instanceof (Number as any), new TypeError('x') instanceof Error].reduce((s, x) => s * 2 + +x, 0);
""",
     [29]),
    ('reducers', """\
const l = [3, 1, 4, 1, 5, 9, 2, 6];
export default () => l.find(x => x > 3) + l.findIndex(x => x > 4) * 10 + l.findLast(x => x < 3) * 100 + (l.some(x => x > 8) ? 1000 : 0) + (l.every(x => x > 1) ? 1e4 : 0) + l.reduceRight((a, b) => a * 2 + b, 0) * 1e5 + [[1, [2]], [3]].flat(2).length * 1e8 + l.flatMap(x => [x, x]).length * 1e9;
""",
     [16429301244]),
    ('namespace', """\
namespace N { export const k = 3; export function f(x: number) { return x * k; } const hidden = 1; } export default () => N.f(4) + N.k;
""",
     [15]),
    ('defaults_scope', """\
const f = (a, b = a * 2, c = () => a + b) => { a = 10; return c(); }; export default () => f(1) + f(1, 5) * 100;
""",
     [1512]),
    ('while_ops', """\
export default () => { let i = 0, s = 0; do { s += i; } while (++i < 5); while (i-- > 0) { if (i % 2) continue; s += i * 10; } for (;;) { if (++i > 3) break; } return s * 10 + i; };
""",
     [704]),
    ('textbuild', """\
export default () => { let s = ''; for (let i = 0; i < 20; i++) s += i; s = s.split('').reverse().join(''); return Number(s.slice(0, 6)) + s.lastIndexOf('1') + s.replaceAll('1', 'xx').length * 1e7; };
""",
     [420918199]),
    ('nested_set', """\
let calls = 0;
const deep = { list: [[1, 2], [3, 4]], one: { two: { three: 3 } }, text: { word: "ab" } };
const at = (i: number) => { calls++; return deep.list[i]; };
export default (audio, clock) => {
  deep.list[1][0] += 5; deep.list[1][1] *= 2; deep.one.two.three -= 1; deep.one.two.three **= 2;
  at(0)[1] += at(1)[0]; at(0)[0] ||= 9; deep.one.two["three"] %= 7; deep.text.word += "c";
  const a = deep.list[0][1]++ + ++deep.list[1][1] - deep.one.two.three-- * 2;
  let x: any = null; (x ??= { y: { z: 1 } }).y.z += 4; const old = deep.list[1][0]++;
  return a * 1000 + deep.one.two.three * 100 + deep.text.word.length * 10 + x.y.z + calls + old / 100;
};
""",
     [11338.08, 36351.14, 77364.2, 144377.26]),
    ('super_set', """\
class A { x = 1; get d() { return this.x * 2; } set d(v) { this.x = v / 2; } }
class B extends A { get d() { return super.d + 1; } set d(v) { super.d = v; super.other = v; super.d += 2; } }
const b = new B(); let shown = 0;
export default (audio, clock) => { b.d = 10; shown += b.other; b.d += 1; return b.d * 100 + b.x + shown; };
""",
     [1718, 1728, 1738]),
    ('angles', """\
const lt = (a, b) => a < b; const f = async <T,>(v: T): Promise<T> => v; class Box<in out T> { constructor(public v: T) {} }
export default (audio, clock) => { const a = 1, b = 2, c = 3; const m = new Map<string, Array<number>>([["a", [1]]]);
  const x = a < b && c > (2) ? 1 : 0, y = lt(a < b ? 1 : 0, c > (b) ? 5 : 4) ? 1 : 0; const z = a ? (q: number): number => q : (q) => -q; const w = a ? (b) : c;
  return x + y * 10 + z(4) * 100 + w * 1000 + m.get("a")![0] * 10000 + new Box<Array<Array<number>>>([[7]]).v[0][0] * 100000 + (a << 2 >> 1) + (8 >>> 1 > 3 ? 0.5 : 0); };
""",
     [712413.5]),
    ('radix', """\
let h = 0;
function add(x: string) { for (const c of x) h = (h * 31 + c.charCodeAt(0)) % 65521; }
const numbers = [0.1, 255, -255.5, 1e15, 123456789, 1 / 3, 4.7, 9007199254740991, 0.001, 0.5, 0, -0.999999999999, 1e-5, 35.999999999999996, 7];
for (const n of numbers) for (let b = 2; b <= 36; b++) if (n !== 1e-5 || b > 2) add(n.toString(b) + "|");
export default () => h;
""",
     [2841]),
    ('private', """\
class Voice {
  #phase = 0;
  static #made = 0;
  constructor(readonly rate = 0.25) { Voice.#made++; }
  #wrap(x: number) { return x - Math.floor(x); }
  next() { this.#phase = this.#wrap(this.#phase + this.rate); return this.#phase; }
  static made() { return Voice.#made; }
  static isVoice(x: unknown) { return x instanceof Voice; }
}
const voices = [new Voice(), new Voice(0.4)];
export default () => voices.reduce((sum, v) => sum + v.next(), 0) + Voice.made() * 10 + (Voice.isVoice(voices[0]) ? 100 : 0);
""",
     [120.65, 121.3, 120.95, 120.6]),
    ('list_methods', """\
const l = [4, 8, 15, 16, 23, 42];
export default () => l.find(x => x > 10)! + l.findIndex(x => x > 10) * 100 + l.findLast(x => x < 20)! * 1000 + l.lastIndexOf(42) * 1e5
  + [[1, [2]], [3]].flat().length * 1e6 + l.flatMap(x => [x, x]).length * 1e7 + l.concat([1], 2).length * 1e9 + (l.every(x => x > 3) ? 0.5 : 0);
""",
     [8.12351622e+09]),
    ('text_methods', """\
const s = 'The quick brown fox';
export default () => s.split(' ').map(w => w[0].toUpperCase() + w.slice(1).toLowerCase()).join('').length + s.lastIndexOf('o') * 100
  + (s.startsWith('The') ? 1e4 : 0) + (s.endsWith('fox') ? 2e4 : 0) + s.substring(4, 9).length * 1e5 + s.repeat(3).length * 1e6
  + s.replaceAll('o', '').length * 1e8 + s.charAt(1).charCodeAt(0) * 0.001 + (s.at(-1) === 'x' ? 0.5 : 0) + [...s].filter(c => c === 'o').length * 1e10;
""",
     [2.17575317e+10]),
    ('async_try', """\
const log: string[] = [];
const late = (ms: number, bad = false) => new Promise<number>((ok, no) => setTimeout(() => bad ? no(new Error('late')) : ok(ms), ms));
async function work() {
  try { log.push('a' + await late(300)); await late(200, true); log.push('never'); }
  catch (e) { log.push((e as Error).message); }
  finally { log.push('end'); }
  return log.length;
}
let done = 0; work().then(n => { done = n; });
export default () => done * 100 + log.join('').length;
""",
     [0, 0, 0, 4, 311, 311, 311, 311, 311, 311, 311, 311, 311, 311, 311, 311, 311, 311, 311, 311]),
    ('async_class', """\
class Steps {
  value = 0;
  constructor(private clock: any) { void this.run(); }
  async run() { for (const target of [1, 0.5, 0]) { this.value = target; await this.clock.wait(1); } this.value = -1; }
}
let steps: Steps | null = null;
export default (audio, clock) => { steps ??= new Steps(clock); return steps.value; };
""",
     [1, 1, 1, 1, 0.5, 0.5, 0.5, 0.5, 0, 0, 0, 0, -1, -1, -1, -1, -1, -1, -1, -1]),
    ('promise_any', """\
let r = 0;
const after = (ms, value, bad = false) => new Promise((ok, no) => setTimeout(() => bad ? no(value) : ok(value), ms));
Promise.any([after(100, 1, true), after(300, 5), after(500, 7)]).then(x => { r += x as number; });
Promise.race([after(600, 100), after(900, 1000)]).then(x => { r += x as number; });
Promise.all([after(200, 1), after(800, 2, true)]).then(() => { r = -1; }, e => { r += e * 1e4; });
export default () => r;
""",
     [0, 0, 0, 5, 5, 105, 105, 20105, 20105, 20105, 20105, 20105]),
    ('nested_functions', """\
const compose = (...fs) => x => fs.reduce((v, f) => f(v), x);
const add = n => x => x + n, times = n => x => x * n;
function counter() { let n = 0; return { up: () => ++n, down: () => --n, get n() { return n; } }; }
const c = counter(); c.up(); c.up(); c.down();
export default () => compose(add(1), times(3), add(-2))(4) + c.n * 100;
""",
     [113]),
    ('iife_and_deep', """\
const depth = (n) => n ? 1 + depth(n - 1) : 0;
export default () => (() => { let t = 0; for (let i = 0; i < 3; i++) t += (function (x) { return x * i; })(10); return t; })() + depth(50) * 100;
""",
     [5030]),
    ('lfo_numbers', """\
export default (audio, clock) => { const p = clock.beats - Math.floor(clock.beats); return p < 0.5 ? p * 4 - 1 : 3 - p * 4 }; const unused = () => ({}) as object;
""",
     [-1, 0, 1, 0, -1, 0, 1, 0, -1]),
    ('lfo_class', """\
class Triangle { constructor(readonly rate: number) {} at(beats: number) { const x = beats * this.rate, p = x - Math.floor(x); return p < 0.5 ? p * 4 - 1 : 3 - p * 4; } }
const shape = new Triangle(1);
export default (audio, clock) => shape.at(clock.beats);
""",
     [-1, 0, 1, 0, -1, 0, 1, 0, -1]),
    ('lfo_closure', """\
const triangle = (rate: number) => (beats: number) => { const x = beats * rate, p = x - Math.floor(x); return p < 0.5 ? p * 4 - 1 : 3 - p * 4; };
const shape = triangle(1);
export default (audio, clock) => shape(clock.beats);
""",
     [-1, 0, 1, 0, -1, 0, 1, 0, -1]),
    ('lfo_names', """\
const at = (shape: string, p: number) => { switch (shape) { case 'saw': return p * 2 - 1; case 'square': return p < 0.5 ? 1 : -1; case 'triangle': return p < 0.5 ? p * 4 - 1 : 3 - p * 4; } return 0; };
export default (audio, clock) => at('triangle', clock.beats - Math.floor(clock.beats));
""",
     [-1, 0, 1, 0, -1, 0, 1, 0, -1]),
    ('record_update', """\
type State = { phase: number; notes: number[]; name?: string };
const next = (s: State, step: number): State => ({ ...s, phase: (s.phase + step) % 1, notes: [...s.notes.slice(-3), step] });
let state: State = { phase: 0, notes: [], name: 'x' };
export default () => { state = next(state, 0.3); return state.phase + state.notes.length * 10 + (state.name === 'x' ? 100 : 0); };
""",
     [110.3, 120.6, 130.9, 140.2, 140.5, 140.8]),
    ('tuple_swap', """\
let [a, b, c = 5] = [1, 2]; const m = { q: [1, { z: 4 }] } as any;
export default () => { [a, b] = [b, a]; const { q: [first, { z, y = 7 }] } = m; [m.q[0], c] = [c, m.q[0]]; return a * 1000 + b * 100 + first * 10 + z + y + c * 1e4; };
""",
     [12121, 51261, 12121, 51261, 12121, 51261]),
    ('late_default', """\
const seen: number[] = []; const f = (x, y = (seen.push(x), x * 2)) => y;
export default (audio, clock) => { f(clock.beats, 1); f(clock.beats); return seen.length * 10 + seen[seen.length - 1]; };
""",
     [10, 20.25, 30.5, 40.75, 51]),
    ('rethrown', """\
class Late extends Error {}
const f = () => { try { throw new Late('one'); } catch (e) { throw new Error(`${(e as Error).message} two`); } };
export default (audio, clock) => { if (clock.beats < 0.4) return 1; return f(); };
""",
     [1, 1, 's.ts line 2: one two']),
    ('rejected', """\
const fail = async () => { throw new RangeError('out of tune'); };
export default (audio, clock) => { if (clock.beats === 0.5) void fail(); return 3; };
""",
     [3, 3, 's.ts line 1: out of tune']),
    ('thrown_object', """\
export default (audio, clock) => { if (clock.beats) throw { message: 'plain words' }; return 3; };
""",
     [3, 's.ts line 1: [object Object]']),
    ('function_fields', """\
function count() { count.times++; return count.times; }
count.times = 0;
const f = (() => { function inner() { return inner.k; } inner.k = 7; return inner; })();
export default () => count() + f() * 100;
""",
     [701, 702, 703, 704, 705, 706]),
    ('number_fields', """\
const all = [Number.MAX_VALUE > 1e308, Number.POSITIVE_INFINITY === Infinity, Number.NEGATIVE_INFINITY === -Infinity,
  Number.MIN_VALUE > 0, Number.MIN_VALUE < 1e-300, isFinite(Number.MAX_VALUE), Number.EPSILON > 0];
let low = Number.POSITIVE_INFINITY, high = Number.NEGATIVE_INFINITY;
for (const x of [3, 1, 2]) { low = Math.min(low, x); high = Math.max(high, x); }
export default () => all.map(x => x ? 1 : 2).join('') + low * 1e7 + high * 1e8 > '' ? Number(all.map(x => x ? 1 : 2).join('')) + low + high * 10 : 0;
""",
     [1111142]),
    ('math_of_none', """\
const none: number[] = [], one = [-3], some = [3, -4, 2];
export default () => (Math.max(...none) === -Infinity ? 1 : 0) + (Math.min(...none) === Infinity ? 10 : 0) + (Math.hypot(...none) === 0 ? 100 : 0)
  + (Math.hypot(...one) === 3 ? 1000 : 0) + (Math.max(...one) === -3 ? 1e4 : 0) + (Number.isNaN(Math.atan2(...one)) ? 1e5 : 0)
  + (Math.min(...some) === -4 ? 1e6 : 0) + (Number.isNaN(Math.max(1, ...[NaN, 2])) ? 1e7 : 0) + (Math.imul(...[3, 5]) === 15 ? 1e8 : 0);
""",
     [111111111]),
    ('math_as_value', """\
const { sin, PI, floor, max } = Math;
const m = Math, name = 'abs';
const shapes: Record<string, (x: number) => number> = { half: x => x / 2, sine: m.sin };
const pick = (what: 'floor' | 'ceil' | 'round') => Math[what](2.5);
export default (audio, clock) => sin(clock.beats * PI) + floor(3.7) * 10 + m.sqrt(16) * 100 + Math[name](-5) * 1000 + max(1, 7, 3) * 1e4 + m.LN2
  + shapes.sine(1) + pick('floor') * 1e5 + pick('ceil') * 1e6 + (typeof Math === 'object' ? 0.25 : 0) + ('sin' in Math ? 0.5 : 0);
""",
     [3275432.28, 3275432.99, 3275433.28, 3275432.99, 3275432.28, 3275431.58]),
    ('enum_worked_out', """\
enum Size { A = 3, B = A * 2, C, D = 'abc'.length, F = 1 << 2 }
enum Flag { None = 0, Fast = 1 << 0, Loud = 1 << 1, Both = Fast | Loud, Big = ~Fast }
enum Name { X = 'x', Y = `y` }
export default () => (Size[6] === 'B' ? 1 : 0) + (Size[Size.C] === 'C' ? 10 : 0) + Size.C * 100 + (Flag[3] === 'Both' ? 1e4 : 0) + (Flag[Flag.Loud] === 'Loud' ? 1e5 : 0)
  + (Flag[-2] === 'Big' ? 1e6 : 0) + (Size[4] === 'F' ? 1e7 : 0) + Size.D * 1e8 + Object.keys(Name).length * 1e9 + ((Name as any).y === undefined ? 0.5 : 0);
""",
     [2.31111071e+09]),
    ('own_value_of', """\
class Money { constructor(readonly amount: number, readonly unit = '$') {} valueOf() { return this.amount; } toString() { return this.unit + this.amount; } }
class Note { constructor(readonly key: string) {} toString() { return this.key; } }
const m = new Money(42), n = new Note('C4'), o = { valueOf: () => 7 }, both = { toString: () => '5' };
const out = [+m, m + 1, +(m > 41), +(m < new Money(43)), m * 2, -m, m - o, Math.max(m, 3), Math.abs(o), +(m == 42), +(n == 'C4'), +(m >= m), m | 1, m ** 2, both * 2, both + 1,
  Number(m), Math.sqrt(new Money(16)), Math.pow(o, 2)];
const text = [n + '!', '!' + n, 'a'.concat(n as any), [n, n].join(), [1, n, null, m].join('-'), `${m}`, String(m), m + '', 'x' + n + m, +(n < new Note('D'))];
export default (audio, clock) => { const i = Math.floor(clock.beats * 4); return i < 1 ? out.reduce((a, x, k) => a + Number(x) * (k + 1), 0) : i < 2 ? text.join('|').length : i < 3 ? Number(text.join('') === "C4!!C4aC4C4,C41-C4--$42$42$4242xC4$4212") : out.length; };
""",
     [28918, 46, 0, 19, 19, 19]),
    ('own_text_joined', """\
class Note { constructor(readonly key: string) {} toString() { return this.key; } }
const text = [new Note('C4') + '!', 'a'.concat(new Note('E') as any, 'b'), [new Note('G'), new Note('A')].join(), [1, new Note('B'), null, undefined, 2].join('-')].join(' ');
export default () => { let sum = 0; for (let i = 0; i < text.length; i++) sum = (sum * 31 + text.charCodeAt(i)) % 65521; return sum + text.length * 1e5; };
""",
     [1916529]),
    ('value_of_throws', """\
let calls = 0;
const bad = { valueOf() { calls++; if (calls % 2) throw new Error('no'); return calls; } };
const chain = { valueOf() { return bad + (inner as any); } }, inner = { valueOf: () => 0.5 };
export default (audio, clock) => { let r = 0; for (let i = 0; i < 3; i++) { try { r += 1 + (inner as any) + (chain as any); } catch (e) { r += 100; } } return r; };
""",
     [204, 114, 210, 126, 216, 138, 222, 150]),
    ('value_of_await', """\
const wait = (ms: number) => new Promise(done => setTimeout(done, ms));
const x = { n: 0, valueOf() { return ++this.n; } };
let sum = 0;
async function run() { for (let i = 0; i < 4; i++) { sum += (x as any) * 10; await wait(200); } }
run();
export default () => sum + (x as any < 0 ? 1 : 0);
""",
     [10, 10, 50, 50, 120, 210, 210, 210, 210, 210, 210, 210]),
    ('length_once', """\
const grow = (l: number[], how: (l: number[]) => void) => { how(l); return l.length; };
const seen: number[] = [];
const a = [1, 2, 3]; a.forEach(x => { if (a.length < 12) a.push(x * 10); seen.push(x); });
const b = [1, 2, 3], bm = b.map(x => { if (b.length < 12) b.push(9); return x * 2; });
const c = [1, 2, 3], cf = c.filter(x => { if (c.length < 12) c.push(9); return true; });
const d = [1, 2, 3], dr = d.reduce((s, x) => { if (d.length < 12) d.push(9); return s + x; }, 0);
const e = [1, 2, 3], es = e.some(x => { if (e.length < 12) e.push(9); return x === 9; });
const f = [1, 2, 3], fi = f.findIndex(x => { if (f.length < 12) f.push(9); return x === 9; });
const g = [1, 2, 3, 4], gs: number[] = []; g.forEach(x => { gs.push(x); g.pop(); });
const h = [1, 2, 3, 4], hf: any[] = []; h.find(x => { hf.push(x); h.pop(); return false; });
const j = [1, 2, 3], je = j.every(x => { if (j.length < 12) j.push(0); return x > 0; });
const k = [1, 2, 3], kf = k.flatMap(x => { if (k.length < 12) k.push(9); return [x, x]; });
export default () => seen.length + bm.length * 10 + cf.length * 100 + dr * 1000 + (es ? 1e5 : 2e5) + (fi + 2) * 1e6 + gs.length * 1e7 + hf.length * 1e8 + (je ? 1e9 : 2e9) + kf.length * 1e10
  + (hf[3] === undefined ? 0.5 : 0);
""",
     [6.14212063e+10]),
    ('accents', """\
const mood = { été: 3, "hiver": 1, 'naïve': 2 };
const été = 5, key = 'été';
class Saison { été = 7; ['naïve']() { return 1; } }
export default () => mood[key] + mood.été * 10 + été * 100 + mood['naïve'] * 1000 + (new Saison() as any)[key] * 1e4 + new Saison().naïve() * 1e5 + Object.keys(mood)[0].length * 1e6 + (key === Object.keys(mood)[0] ? 1e7 : 0);
""",
     [13172533]),
    ('whole_logs', """\
let count = 0;
for (let i = -30; i <= 30; i++) if (Math.log10(10 ** i) === i) count++;
let twos = 0;
for (let i = -60; i <= 60; i++) if (Math.log2(2 ** i) === i) twos++;
export default () => (Math.log10(1000) === 3 ? 1 : 0) + (Math.log10(1e6) === 6 ? 10 : 0) + (Math.log10(100) === 2 ? 100 : 0) + (Math.cos(0) === 1 ? 1000 : 0) + (Math.sin(Math.PI / 2) === 1 ? 1e4 : 0)
  + (Math.log10(1000.1) > 3 ? 1e5 : 0) + (Math.log10(999.9) < 3 ? 1e6 : 0) + (Math.log(1) === 0 ? 1e7 : 0) + Math.floor(Math.log10(1000)) * 1e8 + (count > 50 ? 1e9 : 0) + (twos === 121 ? 2e9 : 0) + (Math.exp(0) === 1 ? 4e9 : 0);
""",
     [7311111111]),
    ('after_an_angle', """\
const show = (...l: any[]) => l.reduce((s, x) => s * 2 + (x ? 1 : 0), 0);
const a = 'aa', b = 'c', c = 3;
function id<T>(x: T) { return x; }
export default () => show(a < "ab", b > "b") + show(a < 'b', c > 2) * 10 + id<number>(1) * 1000 + id<'x'>('x').length * 1e4;
""",
     [11033]),
    ('places_in_lists', """\
const l = [1, NaN, 2, 1, undefined, 1];
export default () => l.indexOf(NaN) + 2 + (l.includes(NaN) ? 10 : 0) + l.lastIndexOf(1, 3) * 100 + l.lastIndexOf(1, -4) * 1000 + l.lastIndexOf(1) * 1e4 + (l.lastIndexOf(1, -10) + 1) * 1e5
  + l.indexOf(1, 1) * 1e6 + l.indexOf(1, -1) * 1e7 + (l.indexOf(undefined) === 4 ? 1e8 : 0) + l.lastIndexOf(1, 100) * 1e9 + (l.lastIndexOf(2, 1) + 1) * 1e10 + 'abcabc'.lastIndexOf('c', 4) * 1e11;
""",
     [205153050311]),
    ('sort_nothing', """\
let given = 0;
const l = [3, undefined, 1, undefined, 2], own = [...l].sort((a, b) => { if (a === undefined || b === undefined) given++; return a! - b!; });
const odd = [5, 1, 4, 2, 3].sort(() => NaN), odder = [2, 1, 3].sort((a, b) => undefined as any), plain = [3, undefined, 10, 1].sort();
const code = (l: any[]) => l.reduce((s, x) => s * 10 + (x === undefined ? 9 : x % 9), 0);
export default () => code(own) + given * 1e6 + code(odd) * 1e6 + code(odder) * 1e12 + (code(plain) === 1139 ? 0.5 : 0);
""",
     [2.13051423e+14]),
    ('long_numbers', """\
const same = [1.4142135623730951 === Math.SQRT2, 0.1 + 0.2 === 0.30000000000000004, 123456789012345680000 === 123456789012345683968, 1e100 > 9.999999999999999e99, 9007199254740993 === 9007199254740992,
  3.141592653589793 === Math.PI, 3.14159265358979323846 === Math.PI, 0.30000000000000004 > 0.3, 1.7976931348623157e308 === Number.MAX_VALUE, 2.718281828459045 === Math.E, 2.2250738585072014e-308 > 0,
  Number('1.4142135623730951') === Math.SQRT2, parseFloat('0.30000000000000004') > 0.3, 1e23 === 1e23, 1e22 === 10 ** 22, 4.35 === 435 / 100, 0.000001 === 1 / 1e6, 1e-7 === 1 / 1e7];
export default () => same.reduce((s, x) => s * 2 + (x ? 1 : 0), 0) + `${1.4142135623730951}`.length * 1e6 + (`${123456789012345680000}` === '123456789012345680000' ? 0.5 : 0);
""",
     [18262143.5]),
    ('far_powers', """\
const near = (a: number, b: number) => Math.abs(a / b - 1) < 1e-5;
export default () => (near(2 ** 100, 1.2676506002282294e30) ? 1 : 0) + (near(1.01 ** 200, 7.316017884674) ? 10 : 0) + (near(2 ** 1000, 1.0715086071862673e301) ? 100 : 0) + (near(2 ** -200, 6.223015277861142e-61) ? 1000 : 0)
  + (near(Math.exp(100), 2.6881171418161356e43) ? 1e4 : 0) + (near(Math.exp(-100), 3.720075976020836e-44) ? 1e5 : 0) + (Math.exp(1000) === Infinity ? 1e6 : 0) + (Math.exp(-1000) === 0 ? 1e7 : 0)
  + (near(10 ** 100.5, 3.1622776601683794e100) ? 1e8 : 0) + ((-2) ** 101 < 0 ? 1e9 : 0) + (2 ** 1024 === Infinity ? 1e10 : 0) + (near(1e200 ** 0.5, 1e100) ? 2e10 : 0) + (0.5 ** 2000 === 0 ? 4e10 : 0);
""",
     [71111111111]),
    ('fields_of_functions', """\
const g: any = () => 1; g.k = 7;
const h = function () { return 2; } as any; h.calls = 0; h.calls++;
let f: any = (x: number) => x; f.a = f.b = 3;
function named() {} (named as any).z = 4;
export default () => g.k + g() * 10 + h.calls * 100 + h() * 1000 + (f.a + f.b) * 1e4 + (named as any).z * 1e5 + f(1) * 1e6 + (g.none === undefined ? 1e7 : 0);
""",
     [11462117]),
    ('catch_patterns', """\
function code(x: unknown) { try { throw x; } catch ({ message, name }: any) { return message.length * 10 + name.length; } }
function pair() { try { throw [3, 4]; } catch ([a, b]) { return a * 10 + b; } }
export default () => code(new Error('abc')) + pair() * 1000 + (() => { try { throw { name: 'x', message: '' }; } catch ({ name: { length } }: any) { return length * 1e6; } })();
""",
     [1034035]),
    ('static_super', """\
class A { static base = 2; static twice() { return this.base * 2; } x = 1; }
class B extends A { static base = super.base + 1; static four = super.twice(); static own = this.base * 10; }
export default () => B.base + B.four * 10 + B.own * 100;
""",
     [3063]),
    ('arrow_return_types', """\
type Fn<A, B> = (a: A) => B;
const f = (x: any): Record<string, any> => x, g = (x: any): Map<string, number> => x;
const isObj = (x: unknown): x is Record<string, any> => typeof x === 'object';
const pipe = <A, B>(fs: Fn<any, any>[]): Fn<A, B> => (x: any): any => fs.reduce((v, h) => h(v), x);
const late = async (x: number): Promise<Record<string, any>> => ({ x });
const nested = (x: number): Map<string, Array<Record<string, number>>> => new Map([['a', [{ x }]]]);
const pick = (c: boolean) => c ? (x: number): Record<string, number> => ({ x }) : (y: number): Record<string, number> => ({ x: y * 2 });
const flag = 1, plain = flag ? (flag) : 2, keyed = { a: flag ? (flag) : 3, b: 4 };
let got = 0; late(5).then(r => { got = r.x; });
export default () => f({ a: 3 }).a + g(new Map([['b', 4]])).get('b')! * 10 + (isObj({}) ? 100 : 0) + (pipe<number, number>([x => x + 1, x => x * 2])(3) as number) * 1000
  + nested(6).get('a')![0].x * 1e5 + pick(true)(1).x * 1e6 + pick(false)(1).x * 1e7 + plain * 1e8 + (keyed.a + keyed.b) * 1e9 + got * 0;
""",
     [5121608143]),
    ('number_types', """\
const x: unknown = 2, s: unknown = 'b';
export default () => ((x as number < 3) ? 1 : 0) + (x as any < 1 ? 10 : 20) + ((s as string > 'a') ? 100 : 0) + (<number>x) * 1000;
""",
     [2121]),
    ('library_thrown', """\
let r = 0;
Promise.reject(new Error('z')).finally(() => { r += 1; }).catch(e => { r += (e as Error).message.length * 10; });
const no = [() => new (Object.keys as any)({}), () => new (Promise.resolve as any)(1), () => new (Array.of as any)(3), () => new (Number.isNaN as any)(1), () => new (Math.sin as any)(1)];
export default () => r + no.reduce((n, f) => { try { f(); return n; } catch (e) { return n + ((e as Error) instanceof TypeError ? 100 : 0); } }, 0);
""",
     [511]),
    ('wait_finally', """\
let r = 0;
export default (audio, clock) => { if (!r) { r = 1; clock.wait(1).finally(() => { r = 2; }); } return r; };
""",
     [1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2]),
    ('remainders', """\
const rest = (x: number, y: number) => x % y;
export default (audio, clock) => { const x = clock.beats * 0.4 - 1; return (x % 0.1) * 1e6 + (rest(x, 0.1) === x % 0.1 ? 1 : 0) + (0.3 % -0.1) * 1e4 + (-0.5 % 0.001); };
""",
     [-98999.001, -98999.001, 1000.999, -98999.001, -98999.001, -98999.001, -98999.001, -98999.001, -98999.001]),
    ('not_null_marks', """\
const m = new Map([['a', 1], ['b', 2]]);
const v = m.get('a')!;
const w = m.get('b')!;
const list = [300, 5, 1000]!;
type T = { a?: { b?: number } };
const t: T = { a: { b: 7 } };
let k!: number; k = 1000!;
export default () => v + w * 10 + m.get('a')! + m.get('b')! * 2 + list[0]! * 100 + list!.length! + t.a!.b! * 1e6 + k! * 1e7 + 'text'!.length;
""",
     [10007030033]),
    ('not_null_once', """\
const m = new Map([['a', 1]]);
const v = m.get('a')!;
const w = m.get('b')!;
export default () => v;
""",
     [1]),
    ('not_null_sum', """\
const m = new Map([['a', 1]]);
export default () => m.get('a')! + m.get('a')! * 2;
""",
     [3]),
    ('sort_quick', """\
const l = [3, -1, 7.5, 0, 7.5, -2, 100, 3, 1e9]; const s = (x: number[]) => x.reduce((a, b, i) => a + b * (i + 1), 0);
export default () => s(l.slice().sort((a, b) => a - b)) + s(l.toSorted((x, y) => y - x)) * 7 + s([...l].sort((a, b) => { return a - b; })) * 3;
""",
     [4.30000055e+10]),
    ('sort_quick_texts', """\
const l = ['pear', 'fig', 'apple', 'fig2', '', 'Zoo', 'fi']; export default () => l.slice().sort().join('|').split('').reduce((a, c, i) => a + c.charCodeAt(0) * i, 0);
""",
     [36906]),
    ('sort_mixed', """\
const l: any[] = [3, 'a', 20, undefined, 'B', null]; export default () => l.slice().sort().join('|').split('').reduce((a, c, i) => a + c.charCodeAt(0) * i, 0) + [3, 20, 100].sort()[0] * 1000;
""",
     [104806]),
    ('sort_nan', """\
export default () => { const l = [3, NaN, 1, 2].sort((a, b) => a - b); return l.length + [2, 1].sort((a, b) => b - a)[0] * 10 + [1, 2, 3].sort((a, b) => a - 2)[0] * 100; };
""",
     [124]),
    ('sort_same_list', """\
export default () => { const l = [2, 1, 3], m = l.sort((a, b) => a - b); m.push(9); return l.length * 1000 + l[0] * 100 + l[3]; };
""",
     [4109]),
    ('sort_long', """\
const l = Array.from({ length: 100 }, (x, i) => (i * 37) % 101); export default () => l.slice().sort((a, b) => a - b).reduce((s, x, i) => s + x * i, 0);
""",
     [331284]),
    ('map_shrinks', """\
export default () => { const l = [1, 2, 3, 4, 5]; const m = l.map((x, i) => { if (i === 1) l.length = 3; return x * 2; }); const f = l.filter((x, i, a) => { a.push(1); return x > 1; }); return m.length * 1000 + f.length * 100 + l.length; };
""",
     [5206]),
    ('list_lengths', """\
export default audio => { const l = [1, 2, 3], o: any = { length: 7 }; let s = 0; for (let i = 0; i < l.length; i++) s += l[i]; return s * 1000 + 'abc'.length * 100 + o.length * 10 + audio.samples().length / 128; };
""",
     [6371]),
    ('keeps_promise', """\
let v = 0; const g = async (n: number) => { await null; let s = 0; for (let i = 0; i < 700; i++) s += [i, i, i, i].map(x => x + 1).length; return s + n; }; g(1).then(x => { v = x; }); export default () => v;
""",
     [2801]),
    ('keeps_promise_thrown', """\
let v = 0; const g = async (n: number) => { await null; const keep = { a: n }; let s = 0; for (let i = 0; i < 700; i++) s += [i, i, i, i].map(x => x + 1).length; await null; for (let i = 0; i < 300; i++) s += [i, i, i, i].map(x => x + 1).length; if (s > 5) throw new Error('late' + keep.a); return s; }; g(7).catch(e => { v = 5; }); export default () => v;
""",
     [5]),
    ('object_is', """\
const list = [Object.is(NaN, NaN), Object.is(0, -0), Object.is(-0, -0), Object.is('ab', 'a' + 'b'), Object.is(1, '1' as any), Object.is(null, undefined), Object.is(list0(), list0()), Object.is(2, 1 + 1)];
function list0(): any { return []; }
export default () => list.reduce((sum, is, i) => sum + (is ? 1 << i : 0), 0);
""",
     [141]),
    ('safe_integer', """\
const list = [2 ** 53, 2 ** 53 - 1, 1 - 2 ** 53, -(2 ** 53), 1.5, NaN, 0, '3' as any, 1 / 0];
export default () => list.reduce((sum, x, i) => sum + (Number.isSafeInteger(x) ? 1 << i : 0), 0);
""",
     [70]),
    ('leading_zeros', """\
const list = [0, 1, -1, 2 ** 31, 2 ** 32, 255, 0.5, NaN, 4096.7];
export default () => list.map(x => Math.clz32(x)).join('').length * 1000 + Math.clz32(300) + list.map(Math.clz32)[8];
""",
     [16042]),
    ('parse_base', """\
const list = [parseInt('12', 99), parseInt('12', 1), parseInt('12', NaN), parseInt('12', 2.9), parseInt('z', 36), parseInt('0x1f', 16), parseInt('12', -3), parseInt('12', undefined)];
export default () => list.reduce((sum, x, i) => sum + (x === x ? x * (i + 1) : 10000), 0);
""",
     [30497]),
    ('replace_empty', """\
const parts = ['abc'.replaceAll('', '-'), ''.replaceAll('', '-'), 'abc'.replaceAll('b', ''), 'aaa'.replaceAll('aa', 'b'), 'xyx'.replaceAll('x', (m, i) => m + i), 'abc'.replace('', '+'), 'ab'.replaceAll('c', '-')];
export default () => parts.join('|') === '-a-b-c-|-|ac|ba|x0yx2|+abc|ab' ? parts.join().length : parts.length;
""",
     [29]),
    ('maxabs1', """\
export default audio => Math.max(...audio.samples().map(x => Math.abs(x)));
""",
     [1]),
    ('maxabs2', """\
export default audio => Math.max(...audio.samples().map(Math.abs));
""",
     [1]),
    ('filter', """\
export default audio => audio.samples().filter(x => x > 0).length;
""",
     [63]),
    ('sortnum', """\
export default audio => { const l = audio.samples().slice().sort((a, b) => a - b); return l[64]; };
""",
     [0]),
    ('sortdown', """\
export default audio => [...audio.samples()].sort((a, b) => b - a)[0];
""",
     [0.984375]),
    ('reduce', """\
export default audio => audio.samples().reduce((s, x) => s + x * x, 0);
""",
     [42.671875]),
    ('loop', """\
export default audio => { let s = 0; for (const x of audio.samples()) s += Math.abs(x); return s; };
""",
     [64]),
]
TYPES = {'every.ts': """\
import type { Shape, Way as Direction } from "./kinds";
import { type Size, half, Way } from "./kinds";
import type * as Kinds from "./kinds";
import type Whole from "./kinds";

// ---- names of types
type Alias = number;
type Either = "a" | 'b' | `c` | 1 | -2 | true | null | undefined | void | never | unknown | any | bigint | symbol | object;
type Leading =
  | { kind: "one"; value: number }
  | { kind: "two", value?: number }
  | [kind: "three", value: number];
type Both = { a: number } & { readonly b?: string } & Partial<Record<string, number>>;
type Lists = number[] | Array<number>[] | readonly string[] | ReadonlyArray<[number, string?, ...boolean[]]>;
type Named = [first: number, second?: string, ...rest: number[]];
type Keys = keyof Both | keyof typeof table | (typeof table)["a"] | Both["a"]["toFixed"];
type Mapped<T> = { [K in keyof T]: T[K] } & { readonly [K in keyof T]?: T[K] } & { -readonly [K in keyof T]-?: T[K]; };
type Renamed<T> = { +readonly [K in keyof T as `get${Capitalize<string & K>}`]+?: () => T[K] };
type Unpacked<T> = T extends (infer U)[] ? U : T extends (...args: any[]) => infer U ? U : T extends Promise<infer U extends number> ? U : never;
type Deep<T, D extends number = 2, L extends readonly unknown[] = []> = T extends object ? { [K in keyof T]: Deep<T[K]> } : L["length"] extends D ? T : never;
type Text = `${Uppercase<"a" | "b">}-${number}` | `plain` | `${string}`;
type Call = (a: number, b?: string, ...rest: number[]) => void;
type Generic = <T, U extends keyof T = keyof T>(value: T, key: U) => T[U];
type Maker = new (a: number) => Counter;
type AbstractMaker = abstract new (...args: never[]) => object;
type Asserting = (x: unknown) => asserts x is number;
type Asking = (x: unknown) => x is string;
type Curried = (a: number) => (b: number) => (c: { d: (e: number) => number }) => number;
type Imported = import("./kinds").Shape | typeof import("./kinds");
type Unique = unique symbol;
type Numbers = 0x1f | 1e3 | .5 | -1;
type Nested = Map<string, Map<string, Array<Set<number>>>>;
type Shifted = Array<Array<Array<number>>>;

interface Point { x: number; y: number, readonly z?: number }
interface Named2<T = {}> extends Point, Pick<Shape, "size"> {
  name: string
  (call: number): string;
  new (call: number): Named2;
  method<K>(this: Point, k: K): K;
  optional?(): void;
  get size(): number;
  set size(value: number);
  [key: string]: any;
  readonly [index: number]: T;
  "quoted-name": number;
  42: string;
  get: number; set?: number; readonly: boolean; new?: number; type: string;
}
declare const outside: number;
declare let another: string, third: { a: 1 };
declare function elsewhere(a: number): string;
declare class Foreign<T> { constructor(a: T); method(): void; static made: number }
declare module "nowhere" { export const x: number; }
declare global { interface Window { x: number } }
declare namespace Far { let y: number; }
declare type Told = string;
declare interface ToldToo { a: 1 }
declare enum Phantom { A, B }

// ---- on values
const table = { a: 1, b: 2 } as const;
const list: readonly number[] = [1, 2, 3] as const satisfies readonly number[];
const pair: [number, string] = [4, "x"];
let later!: number, maybe: number | undefined;
let wide: { a: number; b: (c: number) => number } = { a: 1, b: (c: number): number => c + 1 };
const union: number | string = 5, inter: Both & { c?: 1 } = { a: 1 };
later = 6;
const cast = (<number>(union as unknown)) + (later as any as number) + (maybe! ?? 7) + list[0]! + (table satisfies object).b;
const callback: (value: number, index?: number) => number = (value, index = 2) => value * index;
const nested: Array<Array<number>> = [[1], [2, 3]];
const shifted: Array<Array<Array<number>>> = [[[9]]];
const compared = 1 < 2 && 3 > (2) ? 1 : 0, shiftedRight = 64 >> 2 >>> 1;

function overloaded(a: number): number;
function overloaded(a: string, b?: number): number;
function overloaded(a: number | string, b: number = 3): number { return typeof a === "number" ? a + b : a.length * b; }
function isText(x: unknown): x is string { return typeof x === "string"; }
function sure(x: unknown): asserts x is number { if (typeof x !== "number") throw new Error("no"); }
function certain(x: unknown): asserts x { if (!x) throw new Error("no"); }
function generic<T extends { length: number }, U = T>(this: void, value: T, other?: U): number { return value.length + (other ? 1 : 0); }
const arrow = <T,>(value: T): T => value, asyncArrow = async <T,>(value: T): Promise<T> => value;
const taking = ({ a, b = 2 }: { a: number; b?: number }, [c, d]: [number, number] = [3, 4], ...rest: number[]): number => a + b + c + d + rest.length;
const choosing = (x: number): number => x > 1 ? (x) : (x + 1);
const holding = (x: number) => x ? (y: number): number => y : (y: number): number => -y;

abstract class Base<T = number> implements Point, Named3 {
  public x: number = 1;
  protected readonly y = 2;
  private static count: number = 0;
  static readonly LIMIT: number = 10;
  declare ghost: string;
  z?: number;
  name!: string;
  #hidden: T | undefined;
  override: number = 3;
  abstract size(): number;
  abstract get area(): number;
  protected abstract readonly shape: Shape;
  constructor(start?: number);
  constructor(start: number = 1) { this.x = start; Base.count++; }
  public static total(): number { return Base.count; }
  get double(): number { return this.x * 2; }
  set double(value: number) { this.x = value / 2; }
  keep<K extends T>(value: K): this { this.#hidden = value; return this; }
  hidden(): T { return this.#hidden as T; }
  grow?(by: number): void;
}
interface Named3 { x: number }
class Counter extends Base<number> implements Point {
  override size(): number { return this.x + this.y; }
  get area(): number { return 5; }
  shape: Shape = { size: 1 };
  public override get double(): number { return super.double + 1; }
  public override set double(value: number) { super.double = value; }
  private async later<T>(value: T): Promise<T> { return value; }
}
const made: Counter = new Counter(4), maps = new Map<string, number>([["a", 1]]), empty = new Set<number>, sets: Set<Array<number>> = new Set<Array<number>>();
class Box<in out T> { constructor(readonly_: T) { this.value = readonly_; } value: T; static of<T>(value: T): Box<T> { return new Box<T>(value); } }

type type = number; let type: type = 1; let as = 2 as number, of: number = 3, get = 4, is = 5, readonly = 6, declare = 7, namespace = 8, keyof = 9, abstract = 1;
abstract = as + of;
type
  = 11 as any;

export type { Alias, Both as Together };
export interface Shown { a: number }
export type Exported<T> = T | null;
export declare const promised: number;
export default (audio: { level: number }, clock: { beats: number; [key: string]: unknown }): number | undefined => {
  const total: number = [1, 2, 3].map<number>((v: number): number => v * 2).reduce<number>((a: number, b: number): number => a + b, 0);
  for (const v of list as number[]) later += v as number;
  for (let i: number = 0, j: number = 2; i < j; i++) later += <number>i;
  try { sure("x"); } catch (error: unknown) { later += (error as Error).message.length; }
  sure(5); certain(1);
  made.double = 10;
  let word: string | number = "abc"; if (isText(word)) later += word.length;
  const chained = made?.keep<number>(3)!.hidden()! + (arrow<number>(2) as number);
  label: for (;;) { break label; }
  return cast + total + later + wide.b(1) + callback(2) + nested[1]![1]! + shifted[0][0][0] + compared + shiftedRight + overloaded(1) + overloaded("ab")
    + generic<number[]>([1, 2]) + generic("abc", 1) + taking({ a: 1 }) + choosing(3) + holding(1)(2) + made.size() + made.double + Base.total() + Counter.LIMIT
    + chained + maps.get("a")! + empty.size + sets.size + Box.of<number>(3).value + type + as + of + get + is + readonly + declare + namespace + keyof + abstract
    + half(clock.beats) + Way.Up + pair[0] + (inter.a) + clock.beats! * 100;
};
""",
'kinds.ts': """\
export type Size = "s" | "m";
export interface Shape { size: number }
export const Way = { Up: 7 };
export type Way = number;
export default interface Whole { a: 1 }
export function half(x: number): number { return x / 2 as number; }
""",}
TYPES_BARE = {'every.js': """\
import {            half, Way } from "./kinds";
// ---- names of types
// ---- on values
const table = { a: 1, b: 2 }         ;
const list                    = [1, 2, 3]                                     ;
const pair                   = [4, "x"];
let later         , maybe                    ;
let wide                                          = { a: 1, b: (c        )         => c + 1 };
const union                  = 5, inter                   = { a: 1 };
later = 6;
const cast = (        (union           )) + (later                 ) + (maybe  ?? 7) + list[0]  + (table                 ).b;
const callback                                            = (value, index = 2) => value * index;
const nested                       = [[1], [2, 3]];
const shifted                              = [[[9]]];
const compared = 1 < 2 && 3 > (2) ? 1 : 0, shiftedRight = 64 >> 2 >>> 1;
function overloaded(a                 , b         = 3)         { return typeof a === "number" ? a + b : a.length * b; }
function isText(x         )              { return typeof x === "string"; }
function sure(x         )                      { if (typeof x !== "number") throw new Error("no"); }
function certain(x         )            { if (!x) throw new Error("no"); }
function generic                                     (            value   , other    )         { return value.length + (other ? 1 : 0); }
const arrow =     (value   )    => value, asyncArrow = async     (value   )             => value;
const taking = ({ a, b = 2 }                           , [c, d]                   = [3, 4], ...rest          )         => a + b + c + d + rest.length;
const choosing = (x        )         => x > 1 ? (x) : (x + 1);
const holding = (x        ) => x ? (y        )         => y : (y        )         => -y;
         class Base                                      {
         x         = 1;
                     y = 2;
          static count         = 0;
  static          LIMIT         = 10;
  z         ;
  name         ;
  #hidden               ;
  override         = 3;
  constructor(start         = 1) { this.x = start; Base.count++; }
         static total()         { return Base.count; }
  get double()         { return this.x * 2; }
  set double(value        ) { this.x = value / 2; }
  keep             (value   )       { this.#hidden = value; return this; }
  hidden()    { return this.#hidden     ; }
}
class Counter extends Base                          {
           size()         { return this.x + this.y; }
  get area()         { return 5; }
  shape        = { size: 1 };
                  get double()         { return super.double + 1; }
                  set double(value        ) { super.double = value; }
          async later   (value   )             { return value; }
}
const made          = new Counter(4), maps = new Map                ([["a", 1]]), empty = new Set        , sets                     = new Set               ();
class Box           { constructor(readonly_   ) { this.value = readonly_; } value   ; static of   (value   )         { return new Box   (value); } }
                    let type       = 1; let as = 2          , of         = 3, get = 4, is = 5, readonly = 6, declare = 7, namespace = 8, keyof = 9, abstract = 1;
abstract = as + of;
type
  = 11       ;
export default (audio                   , clock                                           )                     => {
  const total         = [1, 2, 3].map        ((v        )         => v * 2).reduce        ((a        , b        )         => a + b, 0);
  for (const v of list            ) later += v          ;
  for (let i         = 0, j         = 2; i < j; i++) later +=         i;
  try { sure("x"); } catch (error         ) { later += (error         ).message.length; }
  sure(5); certain(1);
  made.double = 10;
  let word                  = "abc"; if (isText(word)) later += word.length;
  const chained = made?.keep        (3) .hidden()  + (arrow        (2)          );
  label: for (;;) { break label; }
  return cast + total + later + wide.b(1) + callback(2) + nested[1] [1]  + shifted[0][0][0] + compared + shiftedRight + overloaded(1) + overloaded("ab")
    + generic          ([1, 2]) + generic("abc", 1) + taking({ a: 1 }) + choosing(3) + holding(1)(2) + made.size() + made.double + Base.total() + Counter.LIMIT
    + chained + maps.get("a")  + empty.size + sets.size + Box.of        (3).value + type + as + of + get + is + readonly + declare + namespace + keyof + abstract
    + half(clock.beats) + Way.Up + pair[0] + (inter.a) + clock.beats  * 100;
};
""",
'kinds.js': """\
export const Way = { Up: 7 };
export function half(x        )         { return x / 2          ; }
""",}
TYPES_VALUES = [219, 256.125, 293.25, 330.375]
BAD = [
    ('export default (audio, clock) => {\n  const a = (clock.beats * 2;\n  return a;\n}', 's.ts line 2: unexpected ;'),
    ('export default (audio, clock) => {\n  return clock.beats * spede;\n}', 's.ts line 2: unknown name spede'),
    ('@D clock.beat', 's.ts line 1: clock has no beat'),
    ('@D audio.loud', 's.ts line 1: audio has no loud'),
    ('@D Math.sine(1)', 's.ts line 1: Math has no sine'),
    ('export default (a, c, note) => note.pitch', 's.ts line 1: note has no pitch'),
    ('const x = 1;', 's.ts: no export default function'),
    ('', 's.ts: no export default function'),
    ('const x = 1;\nexport default () => { x = 2; return x }', "s.ts line 2: x can't be changed"),
    ('@D { clock.beats = 3; return 1 }', "s.ts line 1: it can't be changed"),
    ('@D { 3 = 4; return 1 }', "s.ts line 1: it can't be changed"),
    ('@D { const a = [1]; a = 3; return 1 }', "s.ts line 1: a can't be changed"),
    ('import { x } from "./gone";\n@D x', 's.ts line 1: no file ./gone'),
    ('import { x } from "";\n@D x', 's.ts line 1: no file'),
    ('import { x } from "../../../x";\n@D x', 's.ts line 1: no file ../../../x'),
    ({'s.ts': 'import { y } from "./b";\n@D y', 'b.ts': 'const y = 1;'}, 's.ts line 1: y is not exported'),
    ({'s.ts': 'import y from "./b";\n@D y', 'b.ts': 'export const y = 1;'}, 's.ts line 1: default is not exported'),
    ({'s.ts': 'import { b } from "./b";\nexport const a = 1;\n@D b', 'b.ts': 'import { a } from "./s";\nexport const b = a;'},
     's.ts line 1: ./b imports this file too'),
    ('import { b } from "./s";\n@D b', 's.ts line 1: ./s imports this file too'),
    ({'s.ts': 'import { a } from "./a";\n@D a', 'a.ts': 'import { b } from "./b";\nexport const a = b;', 'b.ts': 'import { a } from "./a";\nexport const b = 1;'},
     'b.ts line 1: ./a imports this file too'),
    ({'s.ts': 'import { y } from "./b";\n@D y', 'b.ts': 'export const y = 1;\nexport const z = 1 +* 2;'},
     'b.ts line 2: unexpected *'),
    ('@D { const a = 1 }', 's.ts line 1: the function returns nothing'),
    ('const a = new Array(clock);\n@D a[0]', 's.ts line 1: unknown name clock'),
    ('@D { throw 1 }', 's.ts line 1: the function returns nothing'),
    ('@D this.x', "s.ts line 1: this can't be used in a script"),
    ('@D audio.points(12)[0]', 's.ts line 1: points() takes one of 8, 16, 32'),
    ('@D audio.points(8)[0] + audio.points(16)[0]', 's.ts line 1: points() takes one of 8, 16, 32'),
    ('@D { const x = 1; return x\n  y }', 's.ts line 2: unknown name y'),
    ('const amp = 3;\nlet amp = 4;\n@D amp', 's.ts line 2: amp is there twice'),
    ({'s.ts': 'import { amp } from "./b"\nconst amp = 3;\n@D amp', 'b.ts': 'export const amp = 1'},
     's.ts line 2: amp is there twice'),
    ('@D { break; return 1 }', 's.ts line 1: unexpected break'),
    ('@D 1\n@D 2', 's.ts line 2: default is there twice'),
    ('@D 1\nimport { x } from "./x"', 's.ts line 2: no file ./x'),
    ('export * from "./x"\n@D 1', 's.ts line 1: no file ./x'),
    ('export { x } from "./x"\n@D 1', 's.ts line 1: no file ./x'),
    ('export default 5;', 's.ts line 1: no export default function'),
    ('export default (a, b, c, d) => 1;', 's.ts line 1: it takes (audio, clock, note)'),
    ('@D "abc', 's.ts line 1: unexpected "'),
    ('@D 12abc', 's.ts line 1: unexpected 12abc'),
    ('/* never closed\n@D 1', 's.ts line 1: unexpected /*'),
    ('@D { const x = 1', 's.ts line 1: it ends too early'),
    ('@D { let a = 1; if (a) { return 1 } }}', 's.ts line 1: unexpected }'),
    ('@D @1', "s.ts line 1: @ can't be used in a script"),
    ('@D { a: 1 }', 's.ts line 1: the function returns nothing'),
    ('const e = 1e; @D 1', 's.ts line 1: unexpected 1e'),
    ('@D ...x', 's.ts line 1: unexpected ...'),
    ('@D (clock.beats, )', 's.ts line 1: unexpected )'),
    ('@D new Date()', "s.ts line 1: Date can't be used in a script"),
    ('import { setInterval } from "timers";\n@D 1', 's.ts line 1: no file timers'),
    ('@D /a+/', "s.ts line 1: RegExp can't be used in a script"),
    ("@D 'a'.replace(/b/, 'c').length", "s.ts line 1: RegExp can't be used in a script"),
    ("@D eval('1')", "s.ts line 1: eval can't be used in a script"),
    ('@log class A {}\n@D 0', "s.ts line 1: @ can't be used in a script"),
    ('class A { @log x = 1 }\n@D 0', "s.ts line 1: @ can't be used in a script"),
    ('function* g() { yield 1 }\n@D 0', "s.ts line 1: * can't be used in a script"),
    ('class A { *[Symbol.iterator]() {} }\n@D 0', "s.ts line 1: * can't be used in a script"),
    ('@D JSON.stringify(1).length', "s.ts line 1: JSON can't be used in a script"),
    ('@D new Date().getTime()', "s.ts line 1: Date can't be used in a script"),
    ("@D Symbol('x')", "s.ts line 1: Symbol can't be used in a script"),
    ('@D globalThis.x', "s.ts line 1: globalThis can't be used in a script"),
    ("@D new Function('return 1')()", "s.ts line 1: Function can't be used in a script"),
    ('const x = await 1;\n@D x', "s.ts line 1: await can't be used in a script"),
    ('async function f() { for await (const x of []) {} }\n@D 0', "s.ts line 1: await can't be used in a script"),
    ("@D { const m = import('./x'); return 1 }", "s.ts line 1: import can't be used in a script"),
    ('with (Math) {}\n@D 0', 's.ts line 1: unexpected with'),
    ("class A { ['a' + 1] = 3 }\n@D 0", "s.ts line 1: a [ ] field can't be used in a script"),
    ('class A { accessor x = 1 }\n@D 0', "s.ts line 1: accessor can't be used in a script"),
    ('class A extends B {}\nclass B {}\n@D 0', 's.ts line 1: B is declared further down'),
    ('@D super.x', "s.ts line 1: super here can't be used in a script"),
    ('@D { return; }', 's.ts line 1: the function returns nothing'),
    ('@D { yield 1 }', "s.ts line 1: yield can't be used in a script"),
    ('@D new.target', "s.ts line 1: new.target can't be used in a script"),
    ('@D { continue; return 1 }', 's.ts line 1: unexpected continue'),
    ('@D { a: for (;;) { for (;;) { break b } } return 1 }', 's.ts line 1: unexpected b'),
    ('return 1;\n@D 1', 's.ts line 1: unexpected return'),
    ('@D { const x; return 1 }', 's.ts line 1: unexpected ;'),
    ('@D { let a = 1; let a = 2; return a }', 's.ts line 1: a is there twice'),
    ('@D { const [a, a] = [1, 2]; return a }', 's.ts line 1: a is there twice'),
    ('@D { x = 3; return x }', 's.ts line 1: unknown name x'),
    ('@D { y; let y = 1; return y }', 's.ts line 1: y is declared further down'),
    ('function f(a, a) { return a }\n@D f(1, 2)', 's.ts line 1: a is there twice'),
    ('@D delete clock', "s.ts line 1: it can't be changed"),
    ('@D { for (const x of [1]) { x = 2 } return 1 }', "s.ts line 1: x can't be changed"),
    ('@D `a${1`', 's.ts line 1: unexpected `'),
    ("@D 'abc", "s.ts line 1: unexpected '"),
    ('@D 1 +', 's.ts line 1: it ends too early'),
    ('@D )', 's.ts line 1: unexpected )'),
    ('@D 0x', 's.ts line 1: unexpected 0x'),
    ('@D 0b12', 's.ts line 1: unexpected 0b12'),
    ('@D 1n', 's.ts line 1: unexpected 1n'),
    ('@D 1.e', 's.ts line 1: unexpected 1.e'),
    ('@D 3px', 's.ts line 1: unexpected 3px'),
    ('@D é', 's.ts line 1: unknown name ?'),
    ('@D #a', 's.ts line 1: unknown name #a'),
    ('@D a?.b = 1', 's.ts line 1: unknown name a'),
    ('@D { return 1', 's.ts line 1: it ends too early'),
    ('@D [1, 2', 's.ts line 1: it ends too early'),
    ('@D { a: 1, b: 2 }.a', 's.ts line 1: unexpected :'),
    ('@D (1, )', 's.ts line 1: unexpected )'),
    ('@D clock.beats = 1', "s.ts line 1: it can't be changed"),
    ('@D (clock.beats, 3) = 1', "s.ts line 1: it can't be changed"),
    ('const x: = 1;\n@D x', 's.ts line 1: unexpected ='),
    ('const x: number | = 1;\n@D x', 's.ts line 1: unexpected ='),
    ('const x: [number, = 1;\n@D x', 's.ts line 1: unexpected ='),
    ('type A = { x number };\n@D 1', 's.ts line 1: unexpected number'),
    ('type A = ;\n@D 1', 's.ts line 1: unexpected ;'),
    ('interface A extends { x: 1 }\n@D 1', 's.ts line 2: unexpected export'),
    ('type A<T extends> = T;\n@D 1', 's.ts line 1: unexpected >'),
    ('const x: (a: number) = 1;\n@D x', 's.ts line 1: unexpected :'),
    ('function f(x: number: number) {}\n@D 1', 's.ts line 1: unexpected :'),
    ('enum A { x = 1 y }\n@D 1', 's.ts line 1: unexpected y'),
    ('type A = `a${`;\n@D 1', 's.ts line 2: unexpected `'),
    ('const x = 1 as;\n@D x', 's.ts line 1: unexpected ;'),
    ('const x: A<number = 1;\n@D x', 's.ts line 1: unexpected ;'),
    ('declare function f(;\n@D 1', 's.ts line 2: it ends too early'),
    ('type A = { [k in string: number };\n@D 1', 's.ts line 1: unexpected :'),
    ('abstract x;\n@D 1', 's.ts line 1: unexpected ;'),
    ('import type { A } from ;\n@D 1', 's.ts line 1: unexpected ;'),
    ('namespace A { return 1 }\n@D 1', 's.ts line 1: unexpected return'),
    ('\n\n\ntype A = {\n  a: number;\n  b: ?;\n};\n@D 1', 's.ts line 6: unexpected ?'),
    ('export { a };\n@D 1', 's.ts line 1: unknown name a'),
    ('export const a = 1; export { a };\n@D 1', 's.ts line 1: a is there twice'),
    ("export * as x from './x';\n@D 1", 's.ts line 1: no file ./x'),
    ("import x from './s';\n@D 1", 's.ts line 1: ./s imports this file too'),
    ("import './none.json';\n@D 1", 's.ts line 1: no file ./none.json'),
    ('export default 1;\nexport default 2;', 's.ts line 2: default is there twice'),
    ('@D 1;\nexport default () => 2;', 's.ts line 2: default is there twice'),
    ("export default 'x';", 's.ts line 1: no export default function'),
    ("import { x } from 'y' with { type: 'json' };\n@D 1", 's.ts line 1: no file y'),
    ("@D { throw new Error('too quiet') }\n", 's.ts line 1: the function returns nothing'),
    ("export default async () => { throw 'bad' };", 's.ts line 1: the function returns nothing'),
    ('type A = { x: number\n@D 0', 's.ts line 2: unexpected default'),
    ('type A = [number\n@D 0', 's.ts line 2: unexpected export'),
    ('type A = number |\n@D 0', 's.ts line 2: unexpected default'),
    ('type = 5 number\n@D 0', 's.ts line 1: unexpected number'),
    ('interface A { x: }\n@D 0', 's.ts line 1: unexpected }'),
    ('interface A extends { }\n@D 0', 's.ts line 2: unexpected export'),
    ('let x: = 5;\n@D x', 's.ts line 1: unexpected ='),
    ('@D (clock as ) .beats', 's.ts line 1: unexpected )'),
    ('const f = (a: number b: number) => a;\n@D f(1)', 's.ts line 1: unexpected b'),
    ('const f = <T(a: T) => a;\n@D f(1)', 's.ts line 1: unexpected ('),
    ('type A<T = T;\n@D 0', 's.ts line 1: unexpected ;'),
    ('type A = T extends U ? 1;\n@D 0', 's.ts line 1: unexpected ;'),
    ('type A = { [K in ] : 1 };\n@D 0', 's.ts line 1: unexpected ]'),
    ('function f(a: number): ; \n@D 0', 's.ts line 1: unexpected ;'),
    ('enum A { b c }\n@D 0', 's.ts line 1: unexpected c'),
    ('enum { b }\n@D 0', 's.ts line 1: unexpected {'),
    ('const enum A { b = clock }\n@D 0', 's.ts line 1: unknown name clock'),
    ('abstract const a = 1;\n@D 0', 's.ts line 1: unexpected ='),
    ('class A implements { }\n@D 0', 's.ts line 2: unexpected export'),
    ('class A { public public x = 1 x y }\n@D 0', 's.ts line 1: unexpected x'),
    ('let a: `x${number`;\n@D 0', 's.ts line 2: unexpected `'),
    ('@D 1 satisfies', 's.ts line 1: it ends too early'),
    ('@D <number clock.beats', 's.ts line 1: unexpected clock'),
    ('declare function f(;\n@D 0', 's.ts line 2: it ends too early'),
    ('namespace { }\n@D 0', 's.ts line 1: unexpected {'),
    ("/x/.test('a');\n@D 0", "s.ts line 1: RegExp can't be used in a script"),
    ('class A { *g() { } }\n@D 0', "s.ts line 1: * can't be used in a script"),
    ('@D { with (clock) { return 1 } }', 's.ts line 1: unexpected with'),
    ('@frozen class A {}\n@D 0', "s.ts line 1: @ can't be used in a script"),
    ("@D JSON.parse('1')", "s.ts line 1: JSON can't be used in a script"),
    ('@D Symbol()', "s.ts line 1: Symbol can't be used in a script"),
    ('const x = await clock.wait(1);\n@D 0', "s.ts line 1: await can't be used in a script"),
    ('for await (const x of []) ;\n@D 0', "s.ts line 1: await can't be used in a script"),
    ("class A { ['a' + 1] = 5 }\n@D 0", "s.ts line 1: a [ ] field can't be used in a script"),
    ("const m = await import('./b');\n@D 0", "s.ts line 1: await can't be used in a script"),
    ("export * as b from './b';\n@D 0", 's.ts line 1: no file ./b'),
    ('@D 10n', 's.ts line 1: unexpected 10n'),
    ('@D Reflect.ownKeys(clock)', 's.ts line 1: unknown name Reflect'),
    ('@D new WeakMap()', 's.ts line 1: unknown name WeakMap'),
    ('@D new Uint8Array(4)[0]', 's.ts line 1: unknown name Uint8Array'),
    ('@D new Float32Array(4)[0]', 's.ts line 1: unknown name Float32Array'),
    ('@D Intl.x', 's.ts line 1: unknown name Intl'),
    ("@D require('./x')", 's.ts line 1: unknown name require'),
    ('@D process.x', 's.ts line 1: unknown name process'),
    ('@D window.x', 's.ts line 1: unknown name window'),
    ("@D '\\u{110000}'.length", 's.ts line 1: a letter this unit does not have: ?'),
    ('import type { A from "./b";\n@D 0', 's.ts line 1: unexpected ./b'),
]
STOPPED = [
    ('class A extends Math {}\n@D 0', "s.ts line 1: Object can't be made with new"),
    ('function a(n) { return b(n) }\nfunction b(n) { return a(n) }\n@D a(3)',
     's.ts line 1: too many calls inside each other'),
    ('function c(n) { return a(n) }\nfunction a(n) { return b(n) }\nfunction b(n) { return a(n) }\n@D c(3)',
     's.ts line 3: too many calls inside each other'),
    ('@D { audio.samples()[3] = 4; return 1 }', "s.ts line 1: 3 can't be changed"),
    ('@D "hello"', 'it gives String, not a number'),
    ('@D `a${1}`', 'it gives String, not a number'),
    ('const a = new Array(100000);\n@D a[0]', 's.ts line 1: its memory is full'),
    ('@D typeof clock', 'it gives String, not a number'),
    ('@D { const f = (x) => x; return f }', 'it gives Function, not a number'),
    ('@D { const f = (x) => x; return [f] }', 'it gives Function, not a number'),
    ('@D { const f = (x) => x; return f(f) }', 'it gives Function, not a number'),
    ('@D { const o = {a: 1}; return o }', 'it gives Object, not a number'),
    ('@D { const o = {a: 1}; return o + 1 }', 'it gives String, not a number'),
    ('@D { const a = [1]; return a + 1 }', 'it gives String, not a number'),
    ('const x = 1;\nexport default x;', 'no export default function'),
    ('@D { return Math.sin }', 'it gives Function, not a number'),
    ('@D { let s = 0; for (const x of 5) s++; return s }', "s.ts line 1: Number can't be gone through"),
    ('@D { while (true) {} return 0 }', 's.ts line 1: too long, or an endless loop'),
    ('let x = 0;\n\nwhile (true) x++;\n@D x', 's.ts line 3: too long, or an endless loop'),
    ('@D { let s = 0; for (let i = 0; i < 1000; i++) for (let j = 0; j < 1000; j++) s += 1; return s }',
     's.ts line 1: too long, or an endless loop'),
    ('@D { const a = [1, 2]; a[0/0] = 1; return 3 }', "s.ts line 1: NaN can't be changed"),
    ('class A extends Array {}\n@D 0', "s.ts line 1: Function can't be made with new"),
    ('@D { const o = { get x() { return 1 }, ...{ get y() { return 2 } } }; return o.x }',
     "s.ts line 1: y can't be used in a script"),
    ('export default class { }', 'no export default function'),
    ('let f; export default f;', 'no export default function'),
    ('@D { throw 5; return 1 }', 's.ts line 1: 5'),
    ('@D { throw { a: 1 }; return 1 }', 's.ts line 1: [object Object]'),
    ("@D { throw new TypeError('x is ' + 3); return 1 }", 's.ts line 1: x is 3'),
    ('@D { const o = {}; return o.x.y }', 's.ts line 1: undefined has no y'),
    ('@D { const o = {}; return o.f() }', 's.ts line 1: f is not a function'),
    ('@D { const o = { a: { } }; return o.a.go(1) }', 's.ts line 1: go is not a function'),
    ('@D { const f = 3; return f() }', 's.ts line 1: Number is not a function'),
    ('@D { let u; return u.x }', 's.ts line 1: undefined has no x'),
    ('@D { let u = null; u.x = 1; return 1 }', 's.ts line 1: undefined has no x'),
    ('@D { const f = () => 1; return new f() }', "s.ts line 1: f can't be made with new"),
    ('@D { return new 3 }', "s.ts line 1: Number can't be made with new"),
    ('@D { for (const x of {}) {} return 1 }', "s.ts line 1: Object can't be gone through"),
    ('@D { const [a] = undefined; return a }', "s.ts line 1: undefined can't be gone through"),
    ('@D { const {a} = null; return a }', 's.ts line 1: undefined has no a'),
    ('@D { return [...5].length }', "s.ts line 1: Number can't be gone through"),
    ('@D { return Math.max(...clock) }', "s.ts line 1: Object can't be gone through"),
    ("const f = async () => { throw new Error('lost') };\n@D { f(); return 1 }", 's.ts line 1: lost'),
    ("@D { Promise.reject('gone'); return 1 }", 's.ts line 1: gone'),
    ("class A { constructor() { throw new Error('no A') } }\nconst a = new A();\n@D 1", 's.ts line 1: no A'),
    ('const f = (n) => f(n + 1);\n@D f(0)', 's.ts line 1: too many calls inside each other'),
    ('@D { const a = []; for (;;) a.push([1, 2, 3, 4]); return 1 }', 's.ts line 1: too long, or an endless loop'),
    ("@D { let s = 'x'; for (;;) s += s; return 1 }", 's.ts line 1: its memory is full'),
    ("@D 'a'", 'it gives String, not a number'),
    ('@D ({})', 'it gives Object, not a number'),
    ('@D (() => 1)', 'it gives Function, not a number'),
    ("@D [1, 'a']", 'it gives String, not a number'),
    ('@D { new Array(-1); return 1 }', 's.ts line 1: its memory is full'),
    ("@D 'a'.repeat(-1)", 's.ts line 1: its memory is full'),
    ('@D (1).toFixed(200)', 'it gives String, not a number'),
    ('@D { class A { get x() { return 1 } } const a = new A(); a.x = 3; return 1 }', "s.ts line 1: x can't be changed"),
    ('class A { f() { return super.g() } }\n@D new A().f()', 's.ts line 1: undefined is not a function'),
    ('@D { const o = Object.freeze({ a: 1 }); o.a = 2; return o.a }', "s.ts line 1: a can't be changed"),
    ('@D { setTimeout(3, 1); return 1 }', 's.ts line 1: Number is not a function'),
    ("@D { 'use strict'; const s = 'abc'; s[0] = 'x'; return s.length }", "s.ts line 1: 0 can't be changed"),
    ('@D [1,2].reduce((a, b) => a.b.c)', 's.ts line 1: undefined has no c'),
    ('@D { const x = 5; x.y = 3; return x }', "s.ts line 1: y can't be changed"),
    ('@D Object.keys(null).length', 's.ts line 1: undefined has no keys'),
    ('@D 5 instanceof 5', 's.ts line 1: Number is not a function'),
    ('@D Object.create(clock)', 'it gives Object, not a number'),
    ("@D Object.defineProperty({}, 'x', {})", 's.ts line 1: defineProperty is not a function'),
]
