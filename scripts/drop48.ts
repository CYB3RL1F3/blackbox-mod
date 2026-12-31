// DROP 48: the pitch falls by 48 semitones on the last beat of every other bar.
// Put it on Pitch with Amount 100 %: there 1 is 12 semitones, so -4 is 48 down.

import { clamp } from "./shapes";

// ---- play with these
const SEMITONES = 48;
const EVERY = 8;                                      // beats from one drop to the next
const LENGTH = 1;                                     // beats it takes, at the end of them
const CURVE = 2;                                      // 1: a straight fall. More: it holds, then dives

export default (audio: Audio, clock: Clock) => {
  const place = ((clock.beats % EVERY) + EVERY) % EVERY;
  const fallen = clamp((place - (EVERY - LENGTH)) / LENGTH, 0, 1);
  return (-SEMITONES / 12) * fallen ** CURVE;
};
