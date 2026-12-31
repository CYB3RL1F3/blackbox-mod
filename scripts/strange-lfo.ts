// STRANGE LFO: irregular, never quite the same, and always on the beat.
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
