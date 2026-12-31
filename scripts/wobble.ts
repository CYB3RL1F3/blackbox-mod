// WOBBLE: a filter LFO that changes its speed on every beat and never leaves the grid.
// Put it on Cutoff, Amount 40 to 80 %. It uses the clock only, so it costs next to nothing.

// ---- play with these
const SPEEDS = [1, 3, 2, 6, 4, 1.5, 8, 2];            // waves in each beat; any length

export default (audio: Audio, clock: Clock) => {
  const beat = Math.floor(clock.beats);
  const place = ((beat % SPEEDS.length) + SPEEDS.length) % SPEEDS.length;   // (before beat 0 as well)
  return Math.sin((clock.beats - beat) * SPEEDS[place] * 2 * Math.PI);
};
