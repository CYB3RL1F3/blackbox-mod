// FILL: three calm beats, then a fill that gets wider and wider on the fourth. A bar told in order, as a score:
// an async function that waits for the beats with clock.wait. On Cutoff, Pan, Slice or a send.

// ---- play with these
const CALM = 0.3;                                     // how far the calm beats go
const HITS = [8, 6, 12, 16];                          // hits in the fill of each bar

let value = 0;
let bar = NaN;                                        // the one that plays

// Waits one after the other stay on the grid. Another bar has begun meanwhile (Play was pressed): this one stops
async function play(clock: Clock, number: number): Promise<void> {
  for (let beat = 0; beat < 3 && bar === number; beat++) {
    value = (Math.random() * 2 - 1) * CALM;
    await clock.wait(1);
  }
  const hits = HITS[Math.abs(number) % HITS.length];
  for (let hit = 1; hit <= hits && bar === number; hit++) {
    value = (hit % 2 ? 1 : -1) * (hit / hits);
    await clock.wait(1 / hits);
  }
}

export default (audio: Audio, clock: Clock) => {
  const now = Math.floor(clock.bars);
  if (now !== bar) {
    bar = now;
    play(clock, now);
  }
  return value;
};
