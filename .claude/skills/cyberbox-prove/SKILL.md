---
name: cyberbox-prove
description: How a CYBERBOX change is proved before it ships. Covers bit-identity of audio, pixel identity and fluidity of screens, note timing, memory and install limits, mutation testing, risks the emulator can't see, severities and the verdict format. Use when proving a builder's patch or a merged release tree, or when writing the tests for a new part.
---

# Proving a change

**The base is the current release, built from its own copy. Every comparison runs the same scenario on base and new.**

## Methods
- **Kernel identity:** run the new kernel against stock's own code in the same emulator (write stock's bytes back to get "before"). Use hundreds of random cases plus edges:
  - lengths 0, 1 and 128–256;
  - denormals, NaN and clamps;
  - wraps;
  - unaligned buffers;
  - mono and stereo.

  Compare every output byte and every piece of state.
- **Whole-firmware audio:** hash each block's output from `fwrig.Sim` runs, base and new, for:
  - the owner's heavy mix (`MIX=1`) with FX3/FX4 sends off and on;
  - samples pitched up and down, Normal and HighQ, reverse;
  - granular pads;
  - every master FX and every insert;
  - EQ edits and glides;
  - delay and reverb resting and restarting.

  Any difference is a blocker.
- **Note timing:** log every note-on (sequence, velocity, sample offset, pitch) and the groove conversions. Run with Groove and Swing changed mid-run, tempo changes, start/stop, edits while playing, and a project load while playing.
- **Screens:** hash the 320×240 framebuffer and the DMA2D start registers after every frame on every page:
  - the page change;
  - steady frames;
  - knob turns;
  - touch;
  - notes playing;
  - themes;
  - folded views.

  Run it with and without BBEXTRA. Then compare the GUI instructions per frame: nothing may be visibly slower, and page changes must be equal or faster.
- **Memory:** check the free room after boot and under load, the DTCM pool's worst case, the J3 layout, and any stock code that still assumes an old buffer size.
- **Install:** the RELEASE image is ≤ 785,651 B, the dev build links, the bank-2 limit holds, and `B2_ID` plus `b2_expect_sum` pair the files. Sector 7 is never written. Without BBEXTRA, the box behaves exactly as before.
- **Upgrade path:** boot the new build over the old build's backup-SRAM and J3 contents, and back. Nothing crashes, nothing gets stuck, and nothing outside the feature's own range is written.
- **Nothing lost:** list every removed or replaced function, hook, patch site, test check and README line, and show the replacement behaves the same. A relaxed test must still prove its original intent.
- **UX parity:** list every new or changed UI element and its existing siblings. Each must have the same options, "..." assign buttons, LFO / CC / Learn, bar following, feedback, saving, and behaviour without BBEXTRA. A gap is major.

## Mutation testing
In a copy of the tree, plant small mutations in the new code, one at a time:
- wrong rounding or a fused multiply-add;
- off-by-one;
- swapped channels;
- a cache that is never reset;
- a missing fallback;
- a wrong surface check.

Run the suites. A mutant that changes sound, pixels or timing and survives is a test gap, and the test must be strengthened.

## Risks the emulator can't see (prove by disassembly or don't ship)
- **Cache and MPU:** CPU writes to a surface or buffer that DMA2D also touches must follow exactly the memory type and ordering of stock's own CPU writes.
- **DMA2D:** a skipped HAL call or register write must not be relied on by any later DMA2D user.
- **FPSCR:** the unit runs with FZ+DN (stock reset 0x080403e4, FPDSCR 0x080403fe). The emulator's FPSCR is 0 unless the rig sets 0x3000000. Run float identity cases with it set, on both base and new.
- **Stack:** a new function's stack depth must fit within its task's stack.
- **Timing:** yields, priorities and SD latency. Use the latency model in `cyberbox-profile`.

## Severity and verdict
- **blocker:** an audio, pixel or timing difference; a fault; a size or install limit broken; a feature lost; the path without BBEXTRA differs.
- **major:** an unproved safety claim with hardware risk; a test gap hiding a behaviour change; a measurable slowdown; a UX parity gap.
- **minor:** everything else.

The verdict is FAIL if there is any blocker or major issue:
```
{verdict, issues: [{severity, title, detail, repro, suggested_fix}], evidence, measurements}
```
