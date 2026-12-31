---
name: cyberbox-profile
description: Measure CYBERBOX's cost in emulation. Covers audio instructions per block (whole runs and function by function), SDRAM reads, GUI instructions per frame, streaming health (underruns, how far ahead) and free memory, for the owner's heavy mix or any scenario. Use before proposing an optimisation, to compare base and new builds, or to chase a problem the owner reports from the unit.
---

# Profiling

Both rigs run from a **built tree's root**: they `import fwrig` from `tests/rigs` and load `fwrig.IMAGE`. Copy them, or call them by path:
```sh
cd <tree> && MIX=1 .venv/bin/python <repo>/.claude/skills/cyberbox-profile/stream.py 3 8 150
```

## stream.py: whole-firmware run
```
stream.py <nwt> <nstream> <blocks> [draw_at] [starve_from] [starve_len] [gui_every] [cellmode] [secs]
```
- **What it runs:** long streamed samples, Wavetable notes, and optionally a new table drawn at `draw_at`. `starve_from` / `starve_len` give the disk task no turn for a stretch, to stress streaming.
- **`MIX=1` is the owner's heavy mix.** `stream.py` defaults to `MIX=0` and `peak.py` to `MIX=1`. It adds:
  - FX1/FX2 sends of 600/500;
  - cutoff -250 and resonance 600, with LFO 2 → cutoff (600) and LFO 3 → resonance (400);
  - two short "h" samples in RAM, retriggered every 47 blocks.
- **Wavetable pads:** the count is `<nwt>`. They play Poly 4 (polymode 2), Attack 800, Detune 12, with `DEC` as the Hold (default 24). Unison stays at its default of 3 oscillators: for the owner's Unison 7 case, add `wtunison="2" ` to the pad's `extra` string in a copy of the rig. `stream.py` also sets up an idle Wavetable pad at (0,3), which `draw_at` switches to a new table.
- **Long samples** are `SEC` seconds (default 60) and streamed from the card.
- **It prints:** per block audio / disk / gui instructions, underruns, partial reads, how far ahead the stream is, free memory (the room between the two allocators), and crashes.
  - The last line is the `SUMMARY`.
- **Owner's scenario:** `MIX=1 stream.py 3 8 150`.

## peak.py: function-by-function profile of chosen blocks
```
peak.py <nwt> <ns> <cellmode> <notes_per_wt_pad> <blocks...>
```
- **What it does:** keeps a shadow call stack and gives instructions per function plus SDRAM reads.
- **Environment:** `MIX` (default 1), `SEC` (sample length in seconds), `REFIRE`, `TOPN`, and `OUT` (where the JSON goes).
- **Example:** `peak.py 3 8 0 4 41` profiles block 41 of the heavy mix with 4 notes per Wavetable pad.
- **DTCM figure:** it prints the DTCM pool's free space up to `POOL_END`. Set `POOL_END=0x1C800` for 2.5 and later (the default 0x1D800 is right up to 2.4).

## GUI cost
- **Count GUI-task instructions per frame, excluding the DMA2D poll spin** (stock FUN_0807abc2), the same way on base and new.
- **Measure page changes** (the full redraw after `set_screen`) and **steady frames** separately.
- **Hash the framebuffer and the DMA2D start registers per frame** to prove the picture is identical.

## Reading the numbers
- **The budget:** one audio block is 128 frames at 48 kHz = 2.67 ms ≈ 1.06 M cycles at 400 MHz.
- **Instructions are not cycles.** The emulator has no caches, no SDRAM latency, no DMA2D timing and instant SD reads. Treat margins near the budget as unproved on hardware.
- **Floats:** the unit flushes denormals to zero (FZ+DN), and the emulator doesn't unless the rig sets FPSCR (see `.claude/agents.md`).
- **Free memory:** the room between the heap pointer (0x24000088) and the permanent pointer (0x2400008C). About 1.04 MB is free after boot on 2.4.
  - Neither allocator returns 0: out of room, they hang.
- **The stock "MB" title figure is the SD card's free space, not memory.**

## SD card latency (to add for streaming questions)
The rigs read the card instantly. For streaming or crash questions, add a latency model to a copy of `stream.py` that delays the disk task's read completions:
- each read costs 0.5–2 ms;
- occasional stalls of 10–250 ms (housekeeping on a SanDisk microSDXC);
- a worst-case mode.

Report underruns and the minimum "ahead" for base and new.
