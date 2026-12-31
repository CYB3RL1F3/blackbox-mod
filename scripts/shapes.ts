// Small tools for scripts, to import: import { noise, travel, clamp } from "./shapes";
// Chosen by itself it plays the four ways of travel: up and back down in a beat, another way on each beat.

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

export default function (audio: unknown, clock: { beats: number }): number {
  const beat = Math.floor(clock.beats);
  const x = 2 * (clock.beats - beat);                 // 0 to 2 while the beat goes by
  return travel(x < 1 ? x : 2 - x, ((beat % 4) + 4) % 4);
}
