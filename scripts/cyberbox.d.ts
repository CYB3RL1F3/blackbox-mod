// What the Blackbox gives a script (CYBERBOX 2.13). It stays on the computer, beside your scripts: with it a code
// editor completes the names and underlines mistakes before the card goes back into the unit, which does not need it.
//
//   export default (audio: Audio, clock: Clock) => Math.sin(clock.beats * 2 * Math.PI);
//
// The function is called again and again, up to 375 times a second. What it returns is the curve:
//   1    the slot's whole Amount up          0    the knob where it is          -1    the whole Amount down
// More is allowed: on Pitch 1 is 12 semitones at Amount 100 %, so -4 is 48 down.

/** Where the music is. The same for every script. */
interface Clock {
  /** The sequencer plays. Stopped, the beats go on at the tempo. */
  readonly playing: boolean;
  /** Beats a minute. */
  readonly tempo: number;
  /** Beats since Play, with the fraction: 4.5 is the middle of the 5th beat. Below 0 in a lead-in. */
  readonly beats: number;
  /** Bars since Play, with the fraction: 4 beats each. */
  readonly bars: number;
  /** Sixteenths since Play, with the fraction. */
  readonly steps: number;
  /** How long a block of sound lasts, in beats: the time from one call to the next. */
  readonly block: number;
  /** Seconds since Play. */
  readonly seconds: number;
  /** 48000, samples a second. */
  readonly rate: 48000;
  /** In an async function: `await clock.wait(0.5)` goes on half a beat later; waits in a row stay on the grid. */
  wait(beats: number): Promise<void>;
}

/**
 * The sound of the pad, left and right mixed to one, before its FX, one block ago (2.7 ms). Only what a script uses is
 * worked out. Silence on an FX's own settings and on a macro: there is no pad.
 */
interface Audio {
  /** How loud the last block was (RMS), 0 to 1. */
  readonly level: number;
  /** Its highest peak, 0 to 1. */
  readonly peak: number;
  /** Its 128 samples, -1 to 1. The dearest way to listen: a loop over them costs 2 to 3 % of the processor. */
  samples(): readonly number[];
  /** The peaks of its 8, 16 or 32 parts. One size a script. */
  points(parts: 8 | 16 | 32): readonly number[];
}

/** What a script exports as its default. A list counts by its last number. */
type Script = (audio: Audio, clock: Clock) => number | readonly number[] | Promise<number>;

/** Calls `run` once, that many milliseconds later. The number it gives is for clearTimeout. */
declare function setTimeout(run: () => void, milliseconds?: number): number;
/** Calls `run` again and again, that many milliseconds apart. */
declare function setInterval(run: () => void, milliseconds?: number): number;
declare function clearTimeout(timer: number): void;
declare function clearInterval(timer: number): void;
declare function queueMicrotask(run: () => void): void;

/** The unit shows none of it: for trying a script on a computer. */
declare const console: Record<"log" | "info" | "warn" | "error", (...values: unknown[]) => void>;
