// FOLLOWER: the louder the pad plays, the higher the value: quick to rise, slow to fall.
// On Cutoff: an auto wah. On a pad's Reverb send with Amount below 0: the reverb makes way for each hit.

// ---- play with these
const GAIN = 4;                                       // quiet sample: more
const RISE = 0.4;                                     // how much of the way it goes in a block of 2.7 ms: 1 is at once
const FALL = 0.02;

let value = 0;

export default (audio: Audio) => {
  const loud = Math.min(1, audio.level * GAIN);
  value += (loud > value ? RISE : FALL) * (loud - value);
  return value;
};
