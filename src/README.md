# The sources, a folder for each family

A file's name is unique in `src/`, so moving a file to another folder changes nothing in the image: `build.sh` compiles `src/*/*.c` and
`src/*/*.S` and links them in the order of their names. An `#include` says the folder (`#include "padfx/padfx.h"`) and `src/` is the only
include path. A new file only needs its folder, and its name in `BANK2_SRCS` (`build.sh`) if it goes in flash bank 2.

The tests are in `tests/`, in folders of the same names. `tests/whole/` is about the whole firmware (its boot, memory, settings and cost)
and `tests/rigs/` holds what the tests share.

| Folder | What is in it |
|---|---|
| `b2` | Flash bank 2: its header, the loader that writes it, where its functions sit |
| `chop` | Slicer, ChopShop, slices and their directions, the pads' Mode list |
| `chord` | Chords on the Keys screen |
| `clips` | Clip pads: `.clip` and `.clipgrp` files, tempo from a selection, Clip Speed, Reverse's reader |
| `core` | What everything shares: the J3 block, stock's functions, the release's name, the crash recorder |
| `eqx` | The master EQ's points and its spectrum |
| `files` | Saving and loading: the requests and screens of every file kind, the sample browser, the WAV reader |
| `filters` | A pad's filter and Fidelity modes |
| `fx` | FX 1 to FX 4: reverb room, crusher, flanger, Confetti, Relapse, Motion, the sends, `.fx` files |
| `grain` | Granular pads |
| `insert` | A pad's insert effect, live input and overdrive |
| `link` | The linker script and its lists, compiler flags for single files |
| `liverec` | Live mode, LIVE REC, the record pre-roll |
| `macro` | MAC1 to MAC4, their list and their LFO |
| `master` | Compressor, clipper, Master FX (VHS, Smash, Prism) |
| `midi` | A CC that moves the knob, PGM Out |
| `modulation` | LFO 2 and 3, the envelope and ducking sources, the knobs' needles |
| `monitor` | The title bar's CPU and RAM readout, the mixer's meters, the profiler |
| `munchi` | Munchi Delay: our two files, and its engine with its licences |
| `name` | Pad and sequence names |
| `osc` | Oscillator pads |
| `padcolour` | Pad and sequence colours, the COLOR menu |
| `padfx` | A pad's own filter and delay |
| `pads` | The pad screens: Main+ and LFO+, pad numbers and order, the empty pad, solo, note repeat |
| `piano` | The piano roll: fold, slice numbers, grid lines, rotate |
| `rev` | The reverb's plate, and Reverse as a modulation target |
| `screens` | Drawing: fills, lines, glyphs, the waveform's labels, the boot picture |
| `scripts` | SCRIPT: `script_*` is the language, `scr_*` its files, engine and screens |
| `seqs` | Sequences: EUCLID, ratchets, conditions, groove, the grid's clipboard, `.seq` and `.seqgrp` files, the MOD SEQ source and MOD page |
| `stepmod` | MOD sequences |
| `stretch` | Clip stretching and its Texture, pitch, tempo detection, resampling |
| `tapescam` | The Cassette effect |
| `theme` | Colour themes |
| `transient` | The Transient insert |
| `usb` | The USB device and host |
| `wavetable` | Wavetable pads: the engine, their voices, knobs and drawing |
| `xml` | `preset.xml`: writing and reading it, projects too big for the memory |
