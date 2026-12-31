# Cyberbox

An unofficial feature mod for the **original 1010music Blackbox** (not the Blackbox 2), built on stock firmware 3.1.9.

> **Not affiliated with, endorsed by, or supported by 1010music.** This repository does not contain 1010music's
> firmware. You supply your own copy, downloaded from 1010music, and patch it yourself. Use at your own risk: this is
> tested on a small number of units, it may misbehave on yours, and running modified firmware may affect your warranty. Don't ask
> 1010music for support on a modded unit; flash stock first.

**Get new builds by email:** sign up at <https://justinjoe.com/blackbox-mod> and I'll send a note when a new build is
out (new FX, fixes). That's all the list is for.

## What it adds (CYBERBOX)

TOOLS shows the release's name as the version (`CYB2.13`). Still two files on the card, `BLACKBOX.bin` and `BBEXTRA.BIN`, and both changed:
copy both. This project is a fork of the blackbox-mod initiated from JOEBOX 2. Nearly everything new lives in the second file: without a matching
`BBEXTRA.BIN` the Blackbox runs as JOEBOX 2 runs without its own (see [The second file](#the-second-file)).

- **Pad and sequence colors.** A `Color:` row on every pad's Conf page and at the bottom of a sequence's Seq tab: Auto (the stock look) or one of 20 colors
  (Red, Crimson, Maroon, Orange, Amber, Gold, Yellow, Lime, Green, Forest, Teal, Sky, Blue, Navy, Violet, Purple,
  Lavender, Magenta, Pink, Brown). The pad or sequence cell is filled with it, in a brighter shade while it plays; the
  selected pad keeps a pink frame, a muted one its red bar. **COLOR** (2.11), on the last position of the lower-right knob
  of the Pads page and of the Sequence Grid, sets it without leaving the page: the 21 choices are there to touch (any
  knob moves the choice too), YES, on the right, gives the color to the selected pad or sequence; CANCEL, on the left, BACK or
  a touch beside the box changes nothing. A pad's cells on the Mixer and on both pages of the FX
  grid take its color the same way. The names on a cell switch between white and dark so they
  stay readable. The colors are the exact ones the screen can show, picked to stay apart from each other. Sequences
  take the same colors, and a sequence's color belongs to the sequence, whichever of its four patterns is current.
  The drawing lives in the second part of the mod
  (`BBEXTRA.BIN`), like Prism: without it the cells keep the stock look and the Color list reads Auto, with `---` for the
  20 colors (a color already set stays in the project).
- **A filter and a delay of the pad's own: Main+** (2.9). Press **MAIN** a second time on a pad's screen, and again to go
  back. Eight knobs, on every pad kind:
  - FILTER: **Cutoff**, **Res**, **Mode** (Low, Band, High, Notch) and **Filter**: Off, On (it filters the pad's whole
    sound) or Delay (a filter delay: the sound itself is left alone, only the repeats are filtered, once more each time).
  - DELAY: **Sync** (1/64 to 1/2, 1, 2, 4 or 8 bars), **Feedback**, **Send** (0 % = off) and **PingPong**. It sounds like
    the Blackbox's own delay effect, but goes straight back into the pad: the direct sound keeps its full level, and an FX
    slot stays free. A new time glides like a tape.
  - Since 2.10 a **Mode** (bottom right) takes the place of PingPong: **Off**, **Normal**, **Sync**, **PingPong** or **PP
    Sync**. Off is where a pad starts, and is the same as Send at 0 %: nothing goes in, repeats that sound ring out, and
    the delay takes no processor time. The knob goes through the modes one by one. Since 2.11 the repeats that ring keep
    their time and their side while you turn it, and take the mode you stop on a quarter of a second later: from Sync to Off
    they no longer move to Normal's Time on the way. Off stops feeding the delay at once. A "..." slot, a MIDI CC and a
    LIVE REC take still change the mode at once, so a take of a turn can move repeats that the turn itself left alone.
    Pick another mode, then turn Send up. On Sync and PP Sync the time is a note's, as
    in 2.9 (a 2.9 pad whose delay was set opens on them, with the same sound, unless a "..." slot moves PingPong or Sync: it
    now runs through the five modes, or the 17 times). On Normal and PingPong the Sync knob is a **Time** knob: 5 ms to 4
    seconds, whatever the tempo. Each keeps its own value and its own "..." slots while the other is on the page. Sync
    also has 1/8T, 1/4T, 1/2T, 1/16D, 1/8D, 1/4D and 1/2D (T = triplet, D = dotted).
  - The order is: the pad's usual Filter and Res, its insert effect, this filter, this delay, then the output and the
    sends to FX 1 to 4. So a filtered delay can go on into a reverb.
  - All eight work like Main's knobs: the three "..." slots (LFO 1 / 2 / 3, ENV, VEL, KEY, MOD SEQ, LIVE REC, MIDI CC with
    Learn), the grey needle, saving in the project and in a `.clip`. A MIDI button on Filter: 0 is Off, 1 and up On, and
    Filter Delay once the CC times the slot's Amount reaches half way: a 0 / 127 button switches Off / Filter Delay at
    Amount 100 %, Off / On at 50 %. On PingPong in 2.9: 0 was Off, 1 and up On. Since 2.10 a CC on the delay's Mode reaches
    the five in turn: 0 Off, 1 to 31 Normal, 32 to 63 Sync, 64 to 95 PingPong, 96 to 127 PP Sync, so a 0 / 127 button
    switches Off / PP Sync. On Time, 0 is 5 ms, 64 is 660 ms and 127 is 4 seconds.
  - The 16 pads share about 20 seconds of stereo delay sound, and silence takes none of it. The time you pick is always
    exact; when the memory is full, new sound is left out of the repeats and DELAY MEM FULL
    shows under the knobs.
  - Cost, counted in emulation: about 0.5 % of the CPU for a pad's filter, 0.9 % for its delay, 1.3 % for Filter Delay.
    A pad with Filter Off and Send at 0 % costs nothing and sounds as in 2.8. Since 2.11 the filter takes about 17 % fewer
    processor cycles, filter and delay together about 27 % fewer, Filter Delay about 32 % fewer (stereo pads, estimated), and
    a silent pad with its filter On next to none. Same sound, bit for bit.
- **One LFO button** (2.9). A second press on **LFO** opens LFO+ (LFO 2 and 3), another goes back, on Granular pads too.
  There is no LFO+ tab any more (without `BBEXTRA.BIN` it is still there).
- **Fixes for freezes that end in a restart** (2.9). The first two are in stock 3.1.9's own code:
  - A USB device on the rear USB-A jack that stops answering could keep the processor for itself: the sound played on while
    the screen and the card stood still, and after 10 seconds the Blackbox restarted (or showed the WDG1 screen). The USB
    part now sleeps between two tries, also with a connected device that keeps refusing what it is sent, once the screen has
    had no time for 0.1 second. A device that describes itself wrongly no longer blocks the Blackbox when it is plugged in.
    A MIDI device that works is served exactly as before.
  - A damaged WAV file could make the card part read the same place for ever, and a WAV whose header never got its length (a
    streamed recording) made it read the whole file 8 bytes at a time. Both now open, or are refused, at once.
  - A clip stretched with Keyframe could stop everything once it reached 5 minutes 49 seconds of its file (at 48 kHz). It
    plays on. (Past that point the Keyframe model may sound wrong: use Smooth or Cyclic for such long files.)
  - A project with many notes (from about 1,900 in all; stock 3.1.9 has the same fault, with more notes) stopped the Blackbox
    when it was opened, also at power-on when it was the last one used. Since 2.10 such a project is read in pieces, up to
    the 15,360 notes the Blackbox can hold. A project that can't be read (a damaged file) says so, `Project not loaded` and
    why; as before, another project of the card opens instead. A Pack of such a project no longer locks the screens.
  - When no project of the card can be read, the Blackbox makes an empty `New Preset`. Until 2.10 it wrote it over the
    project of that name, if there was one. That file is now kept beside the new one, as `preset.old` (`preset 2.old` if that
    name is taken), and the message says so. To get it back, on a computer: in the folder `Presets\New Preset`, delete
    `preset.xml` and rename `preset.old` to `preset.xml`. Do that before you delete or Clean that project on the Blackbox.
  - A section of the Song lasts as long as the longest pattern it calls. In 2.8 and 2.9, a `.seq` load or a PSTE over one of
    its sequences left the section at its old length until the next change of a Step Count or a Step Len by hand. Since 2.10
    it follows at once, after a `.seqgrp` too.
  - On the FX grid's FX 3 / FX 4 page, a finger on a send bar moved the pad's FX 1 / FX 2 send (the knobs were right). Since
    2.10 it sets FX 3 / FX 4, as the knobs do.
  - The WDG1 crash screen says more: where the card and screen tasks stood, what they were waiting for, and the USB state.
    A photo of it is the best bug report.
- **Clips Order** (2.8; TOOLS, Main tab, after Monitoring). `Top to bottom`, the default, puts pad and sequence 1 at
  the top left of every 4 x 4 grid and 16 at the bottom right; `Bottom to top` is the Blackbox's own order (1 at the
  bottom left). It turns the Pads screen, the Sequence Grid, the Mixer and its Mute / Solo page, the FX grid, the pad and
  sequence pickers, the small grid icon of the title bar and the Song screen's grids. One setting for the unit, kept on
  the card, no project is changed: pad 16 stays pad 16, with its sound, its MIDI note and its sequences. The piano
  roll's rows stay as they are, and so does a 4 x 4 MIDI controller: in `Top to bottom` its rows and the screen's run
  opposite ways.
- **Save and load a pad: `.clip` files** (2.8).
  - **SAVE** and **LOAD** are in the pad's Mode list, under Wavetable; on an empty pad's screen the button is **CLIP**.
  - The file has everything a project keeps for the pad: its mode, settings, modulation, slices, LIVE REC takes, color
    and name. A sample is referred to by its place on the card, not copied. When it is no longer there, the screen says
    so for 5 seconds and the pad stays as it was.
  - Loading on a pad that plays fades the old one out in about 10 ms; the new one starts at the next bar (a Clip pad: at
    its Launch Quant; a pad a sequence plays: at that sequence's next note). Since 2.11 **UNDO** on the Pads page takes it
    back (see `.clipgrp` below).
- **Save and load a sequence: `.seq` files** (2.8).
  - **SAVE** is in the piano roll's mode list, under MIDI; **LOAD** is on the Sequence Grid, above UNDO, and goes to the
    selected cell. Every type works: Pads, Keys, MIDI, EUCLID, MOD.
  - The file has the sequence's four patterns with their notes, its settings, name and color.
  - Loading over a sequence that plays: the new one starts exactly where the old one's loop starts again, nothing else
    moves, and the cell shows that it waits. One sequence can wait at a time. UNDO brings the old one back the same way.
  - Good to know: a file whose Quant is longer than the old sequence's loop may start between two of its Quant lines; its
    first pass then stays silent until the next line, as the Blackbox's own loops do. In a stopped sequence, PLAY pressed
    in the very first moment after the load (a few seconds for the longest files) plays the old one once through first.
    After a project load or New there is nothing to undo (2.11; before, UNDO put the old project's sequence into the new one,
    and as the first act after switching on it emptied sequence 1; the Blackbox's own 3.1.9 does both).
  - Both kinds use the Blackbox's own keyboard and browser. The first save makes the folders `\Clips` and `\Sequences`.
    A name already taken: since 2.10 the Blackbox asks, **REPLACE**, **KEEP BOTH** (a number after the new one, `Bass 2`) or
    **CANCEL**; in 2.8 it was always the number. In the browser, File offers Rename and Delete. Projects are saved exactly as
    before. All of this needs `BBEXTRA.BIN`.
  - Making a folder keeps the card busy for up to about a second, once per folder and per card. When many long samples
    stream at that moment they can cut briefly, as they can with the Blackbox's first save of a new project: do the first
    SAVE of a clip and of a sequence with the transport stopped. The saves after it take about 30 ms.
- **Save and load a whole page: `.clipgrp` and `.seqgrp` files** (2.10). On the Pads page and on the Sequence Grid the
  lower-right knob has the buttons **SAVE** and **LOAD**. Since 2.11 the Pads page's fourth position reads SAVE, LOAD, UNDO
  and COLOR; the grid's first one SAVE, LOAD, UNDO and OFF, and its fourth one COLOR. The grid's CLR is on the position with
  CUT, COPY and PSTE.
  - SAVE writes the page as one file: all 16 pads as a `.clipgrp` (in `\Clips`), all 16 sequences with their four patterns
    as a `.seqgrp` (in `\Sequences`). The name proposed is the project's, then the one you last saved or loaded.
  - LOAD lists both kinds. A `.clip` or a `.seq` goes to the selected pad or cell, as ever; a `.clipgrp` or a `.seqgrp`
    replaces the whole page, empty places included.
  - Pads and sequences are two files: to take both to another project, save and load both. Neither has the FX and their
    settings (each FX has a file of its own, below), the tempo, the Song or the Mixer's mutes; the pads' levels, sends, modulation, slices, LIVE REC takes, names
    and colors are there. Samples are referred to by their place on the card, not copied.
  - Loading pads while they play: all 16 fade out at once and the new ones start again together, at the next bar (a
    Clip pad: at its Launch Quant; a pad a sequence plays: at its next note).
  - **UNDO** on the Pads page (2.11) takes back the last `.clipgrp`, or the last `.clip`, wherever it was loaded from: those
    pads come back as they were just before, sound, settings, slices, zones, sends and LIVE REC takes, the same way a load
    brings them in. What was changed on them since goes with it; mutes stay as they are. One step: UNDO is grey when there is
    nothing to take back, also after a project load, New or power off. It works from a hidden file in `\Clips` that a computer
    may show (`.undo1.clipgrp`, `.undo2.clipgrp`; both can be deleted).
  - Because there is UNDO, LOAD no longer asks before it replaces the page. Only when the old pads cannot be kept, with a
    full card for instance, it stops and asks: `No UNDO: card full`, `Replace all 16 pads?`, **REPLACE** or **CANCEL**. CANCEL
    leaves everything as it was. (A single `.clip` goes in and says `Loaded, no UNDO: card`.)
  - Loading sequences while they play: the old ones go on to the next bar, and there all 16 change together, from the
    start of their loops, those that ran run, those that were stopped stay stopped. The cells show that they wait. **UNDO**
    brings the old grid back the same way, so there is no question.
  - Samples that are no longer on the card: the rest is loaded, those pads keep their settings and stay silent, and the
    screen names the first one and says how many more there are, for 5 seconds.
  - REPLACE is safe: the new file is written whole beside the old one before the old one goes. Without `BBEXTRA.BIN` the
    fourth position is not there.
- **Save and load an FX: `.fx1` to `.fx4` files** (2.11). On an FX's own page (INFO on FX 1, 2, 3 or 4) and on its OUT page,
  touch **FILE**, left of OUT: a small menu with **SAVE**, **LOAD** and **UNDO**. Touch anything else to close it.
  - SAVE writes that FX alone, in `\FX`: its Type and all its knobs, those of the OUT page too, and its modulation. FX 1
    makes a `.fx1`, FX 4 a `.fx4`. The name proposed is the Type's (`Munchi`). Not in it: how much each pad sends to the FX.
  - LOAD lists the files of that FX only. What you pick is in at once, also while it plays, exactly as if you had turned all
    those knobs by hand. The other FX and the pads' sends stay as they are.
  - UNDO brings that FX back to what it was before its last LOAD, once. Each FX has its own; another project or New ends it.
  - Names already taken, Rename, Delete and a full card: as for the files above. Without `BBEXTRA.BIN` there is no FILE.
- **Names for pads and sequences.** Up to 12 characters, saved with the project.
  - A sequence: **EDIT** on the piano roll, then **Rename**. The name shows on the Sequence Grid (a strip along the
    top of its cell) and in the title bar, in place of "Seq 3".
  - A pad: tap its name at the top of the pad's editing screen. The name shows wherever the pad's sample name showed:
    the Pads screen and the FX grid (the same two short lines a sample name gets), the Mixer, and the top of the
    pad's screens (editing, Waveform, step editor and the others).
  - It is the Blackbox's own naming keyboard: OK keeps the name, Cancel leaves it as it was, and an empty name goes back
    to the stock label.
  - Names need `BBEXTRA.BIN` too: without it there is no Rename entry and the screens show the stock labels, but the
    names stay in the project and come back with it.
- **Oscillator, a new pad mode** (in a pad's Mode list, just before Wavetable). No sample needed: the pad is a classic
  analog-style oscillator, drawn band-limited so high notes stay clean. On the POS page:
  - **Shape:** Saw, Square, Triangle, Sine or Noise.
  - **Width:** the Square's pulse width, 5 to 95 (50 is a square; narrow pulses thin out as on an analog synth).
  - **Sub:** a square one octave down under it, 0 to 100 %.
  - **Detune:** 0 to 50 cents. Above 0, two more oscillators either side, one left, one right (unison).
  - **Sync:** hard sync, Off or 1.0x to 8.0x: the heard oscillator runs at that multiple of the note and restarts with
    every cycle of it (the classic sync sweep, played from the knob).
  - **FM:** 0 to 100 %, how far a sine at the FM Ratio bends the oscillator's phase (bells, metal, growl).
  - **FM Ratio:** that sine's pitch, 0.5, 1, 1.41, 2, 3, 3.5, 4, 5, 6, 7 or 8 times the note.
  - **Decay:** how long a note lasts, as on Wavetable (the same setting): 0.1 s to 60 s, or Hold.
  A pad that has never been an Oscillator or a Wavetable starts as a Saw, Width 50, Sub 0 %, Detune 0, Sync Off, FM
  0 %, FM Ratio 1, Decay 4 s. Decay and Detune are the Wavetable's own two settings, so a Wavetable pad turned into an
  Oscillator keeps them; the other rows, Shape included, stay as you left them when a pad leaves Oscillator and comes
  back, also across a save and load. A note keeps the settings it started with: a change sounds from the next note. Everything else a
  Sample pad has works on it as on Wavetable (pitch, the envelope, the filter, the LFOs, the insert, the sends, the Keys
  screen, the sequencer, MIDI, Live Mode). An empty pad works and shows its shape's name on the Pads screen, the FX grid and the Mixer. Like
  Wavetable it needs `BBEXTRA.BIN`, and a project saved with an Oscillator pad opens on stock firmware as a plain Sample
  pad.
  - **The wave on screen:** the top of the pad's editing screen shows a small picture of one cycle of its wave beside
    the pad's name (on an empty pad, the shape's name); the Waveform screen shows that cycle across the screen with the
    shape's name over it. Both follow Shape, Width, Sync, FM and FM Ratio as you turn them (Sub, Detune and Decay don't
    change one cycle's picture). With FM Ratio 0.5, 1.41 or 3.5 the wave doesn't repeat every cycle of the note, so the
    picture is the note's first cycle. On the Waveform screen the bottom-left knob is the Shape and the bottom-right
    knob is FM, the top-left knob the Width and the top-right knob the Sub: the same settings as the Pos page's rows,
    saved with the project.
- **Wavetable, a new pad mode** (last in a pad's Mode list). No sample needed: the pad plays one of 20 built-in
  wavetables (Analog, Warm, Strings, Choir, Glass, Organ, PWM, Sync, FM, Air, Hollow, Formant, Bright, Additive,
  Harmonic, Comb, Reed, Brass, Digital, Dream), each a set of waves that morph from one into the next. On the POS page:
  - **Wave:** which wavetable.
  - **Position:** where in it a note starts.
  - **Sweep:** how far the sound travels through the wavetable while the note plays (-100 % .. +100 %).
  - **Decay:** how long a note lasts, 0.1 s to 60 s. The note fades over that time (most of the way at full level, out
    to silence at the end) while it sweeps. Or Hold (below).
  - **Detune:** 0 to 50 cents. Above 0, two more oscillators either side, one left, one right: a wide pad.
  - **Unison:** 3, 5 or 7 oscillators a note when Detune is above 0 (3, the default, is the sound so far); 5 and 7
    add oscillators between the centre and Detune's pair, the lower ones left, the upper ones right.
  Everything else a Sample pad has works on it as usual: pitch and fine tune, level, pan, the envelope (its Attack makes
  a slow swell), the filter, Fidelity, Saturation, the insert, LFO 1 / 2 / 3 and the modulation, the sends, the Keys
  screen, the sequencer and MIDI. The waves are band-limited, so high notes stay clean. An empty pad works: it needs no
  file, and on the Pads screen, the FX grid and the Mixer it shows its wavetable's name until you give it one. (An empty pad gets LFO 1's settings
  when it becomes a Wavetable or Oscillator pad, and loses them again when it leaves; an ordinary empty pad has none, as
  on stock.) Coming back to Wavetable from another mode, Wave starts again at Analog; Position, Sweep, Decay and Detune
  are kept. Wavetable lives in the second part of the mod, so it needs `BBEXTRA.BIN` like Prism and Confetti do. A
  project saved with a Wavetable pad opens on stock firmware as a plain Sample pad (or an empty one).
  - **The wave on screen:** the top of the pad's editing screen shows its wave at the pad's Position beside the pad's
    name (on an empty pad, the wavetable's name); the Waveform screen shows its 8 waves one behind the other, the one at
    the Position bright on top, with the wavetable's name over them. There, the bottom-left knob picks the wavetable (Wave) and the
    bottom-right knob sets the Position (Pos), the top-left knob the Sweep and the top-right knob the Decay (Detune stays
    on the Pos page): the same settings as the Pos page's rows, saved with the project. Both
    screens follow the knobs.
    While a wavetable is still being drawn (just after a pad first plays it), they show no wave yet.
- **WT, OSC and CLIP buttons on an empty pad.** The top row of the screen an empty pad opens (Record / Load) reads
  1x / Multi, WT, OSC, CLIP, LOAD (2.8; `Load`, `Osc`, `Wavetable` before). LOAD is the sample browser as before, CLIP
  opens the `.clip` files (above). A tap on OSC or WT makes the pad an
  Oscillator or Wavetable pad, as picking it in the Mode list does (a pad that was one before gets its Shape or
  wavetable back), and opens its Waveform screen, with Shape / FM (Oscillator) or Wave / Position (Wavetable) on the
  two bottom knobs. Not while recording. An empty Oscillator or Wavetable pad then opens its own screens, not the
  Record / Load screen; an empty Sample pad opens it as before.
- **Starting values.** The first time a pad becomes an Oscillator or Wavetable pad, Poly Mode goes from Mono to Poly 4
  (so chords play), and a Wavetable pad also gets Detune 12 and Attack 800 ms (each only if it was 0). Later mode
  changes leave them alone, and they stay if the pad goes back to Sample.
- **Playing pads light up.** An Oscillator or Wavetable pad shows it is playing on the Pads screen, like a sample pad,
  whatever plays it (pad, sequencer, Keys, MIDI, Live Mode).
- **Hold**, the last Decay step (Oscillator and Wavetable): the note keeps its full level and has no length of its own.
  With Launch Mode Gate or Toggle it sounds as long as the pad, key or step holds it, however long, then the pad's
  Release ends it. With Trigger (which ignores letting go) it lasts 60 s and fades out over its last 20 ms; a note that
  saw Trigger at any point does the same, so switching Launch Mode never leaves one droning. On Wavetable, Sweep travels
  across those 60 s.
- **Sustain 0** (Oscillator and Wavetable): a note whose envelope has died away in a Sustain of 0 stays parked
  (silent and kept, nothing rendered) while a pad, key or step holds it (Launch Mode Gate or Toggle), as a stock
  sample voice does: raise Sustain and it sounds again. With Trigger (nothing can hold the note), or on a note that saw
  Trigger at any point, it ends there, whatever its Decay.
- **Lighter Wavetable notes:** each Wavetable note takes less of the CPU (about 17 % less with Sweep at the
  default Unison 3, 9 to 30 % less in the other settings), with exactly the same sound, bit for bit. Long notes cost
  the same as short ones while they play; they just play longer, so more of them sound at once.
- **Lighter delay and reverb at rest:** after 60 s with nothing sent, the delay already stopped working; now its OUT
  page's Level and Low Cut stop with it (about 1,800 to 5,000 fewer instructions every audio block, the most with Low
  Cut on and Level away from 0 dB). The reverb's pre-delay takes the 48.5 KB it can ever use instead of 512 KB, so
  about 460 KB more memory is free after boot. Same sound, bit for bit.
- **Lighter pitched samples:** a stereo sample that plays off its own pitch (a note above or below its root, or a file
  that is not at 48 kHz) takes less of the CPU: both channels are resampled in one pass, and while a sample pitched down
  has not yet moved on to its next source sample, the same interpolation is reused. About 10 % less for that
  resampling pitched up in Normal, 7 % in HighQ, about 19 % pitched down a fourth, with exactly the same sound, bit for
  bit. Mono samples and the machine Fidelity settings play as before.
- **Lighter sequencer:** with 16 sequences playing, the sequencer takes about 15,000 fewer instructions every audio
  block (about 1.4 % of the CPU). The same notes at the same times, the same sound.
- **Lighter granular pads:** a Granular pad's two channels are resampled in one pass, about a quarter less work for
  that part. Same sound, bit for bit.
- **Lighter effects and mixing:** the Filter, the FX 3 / FX 4 sends, EQ points 5 to 60, TapeScam (about 14 % less on its
  heaviest settings), the Clipper, Smash and VHS, the Phaser, Flanger and Transnt inserts, and the mixing of the pads
  into the outputs and the clearing of their buffers (about 13 % less of a busy block) all take less of the CPU. Same
  sound, bit for bit.
- **Quicker screens:** outlines, lines and doubled text on every screen, the piano roll's grid, small filled boxes
  such as the Sequence Grid's cells, and the Wavetable Waveform view are drawn with less work: a page change up to
  about half the work (the Sequence Grid about 44 % less), the piano roll about half a frame, the Waveform view about
  60 % less a frame. The same pixels.
- **Lighter heavy blocks (2.6):** the work that piles up in the heaviest audio blocks is smaller, with exactly the same
  sound, bit for bit:
  - a Filter crossing its centre (low-pass <-> high-pass) runs both sides in two passes over one shared input stage:
    about 14 % less for that voice in that block;
  - a Filter that comes on with a note starting inside the block skips the silent frames before the note (a note
    starting halfway through: about half the work);
  - a Filter with drive (Res above its default) on a stereo voice: about a quarter fewer processor cycles (estimated);
  - Stretch's Smooth and Cyclic models read their grains with about a quarter less work, and almost none when a grain
    sits exactly on a sample;
  - the reverb's first block after power-on no longer clears lines that are already clear: about 19 % less for that
    block with Room, about 40 % less with Plate (a Type change still clears);
  - the delay's read while its Time glides: about 45 % fewer processor cycles (estimated) and 5 % fewer instructions.
  In a heavy test project (a ChopShop loop with Stretch, a Filter LFO, delay, reverb and a 3-note Wavetable chord) the
  heaviest block takes about 5 % less work, about 9 % with the crossing spread below, and the average block about
  1.4 % less (counted in the emulator; the unit's own figures can differ).
- **Filter crossings spread over two blocks (2.6, a deliberate change to the sound).** When several voices' Filter
  crosses its centre between low-pass and high-pass in the same audio block (a chord, a Poly pad, pads on one LFO),
  the 1st, 3rd, 5th ... switch in that block and the 2nd, 4th ... one block (2.67 ms) later; a voice that waits keeps
  its filter as it was for that one block. Each voice's crossfade still lasts one block (2.67 ms), the whole crossing
  is done within 5.3 ms, and no voice waits twice running. A voice that crosses alone, a Filter going off <-> on, a
  Filter that stays on one side, and everything else sound exactly as before, bit for bit. The Filter work of the
  heaviest block of a crossing is about 16 % less with 3 voices, 24 % less with 4.
- **Lighter project loads (2.6):** loading a project (and New) clears every list of pad settings first; the clearing
  now takes half the work, so the longer lists that slice Directions need cost nothing extra. On a test project the
  clearing went from 382,088 to 197,967 instructions, and the whole load from 22.86 M to 22.67 M (-0.8 %; counted in
  the emulator). The same settings, written in the same order. Correction: an earlier note here said this made "a
  periodic screen frame" (every third one) about 4 % lighter. That frame was an emulator artefact: the test project
  never loaded (one setting was written twice), so stock kept retrying "New Preset", and every third frame was that
  retry. With the project loaded, some screens still have a regular heavier frame, which this change does not touch:
  the EQ screen's spectrum every 3rd frame (about 400,000 instructions against 175,000) and the Mixer every 2nd (about
  54,000 against 14,000).
- **Lighter screens (2.6):** the EQ screen's spectrum draws its line in one pass instead of one call per pixel, and
  builds its window and bit-reverse tables once: about 41,000 instructions less a frame on the EQ screen (-13.8 %),
  and opening it is lighter too (-27,617). Every screen frame also saves about 1,900 (the FX3 / FX4 sends read in one
  pass) and the title bar's CPU / RAM readout about 1,500 each time it is drawn. The same pixels and the same sound
  (counted in the emulator).
- **Sample streams aligned again (2.6):** the 1,230 sample-stream buffers start on 32-byte boundaries, as on stock and
  2.4 (2.5's larger block of mod settings had moved them 16 bytes off, so two buffers could share a cache line). The
  same sound.
- **Root Note** on an Oscillator or Wavetable pad sets the pitch a pad press plays (C4 by default). Notes from the Keys
  screen, MIDI, Live Mode and the sequencer always play their own pitch, whatever the Root Note: transpose those with
  Pitch. Every note from 0 to 127 plays at its own pitch with any Root Note.
- **Switching a pad to Oscillator or Wavetable** clears the sample settings that would fight the oscillator: loop,
  reverse, loop fade, start, length and multisample. A pad that had a sample keeps the file: the Pads screen still shows
  the sample's name, and it stays loaded (see Known issues for going back to Sample).
- **The Mode list is two columns of five now**, to make room for Oscillator and Wavetable: Sample, Clip, Slicer,
  ChopShop and Granular on the left, New Rec, New Multi, Oscillator and Wavetable on the right, and the buttons are a
  little shorter. Granular moved to the left column and the rest moved up, so look before you tap. Without
  `BBEXTRA.BIN` the list keeps this layout, with `---` for Oscillator and Wavetable (picking one leaves the pad as it
  is).
- **Cut, Copy and Paste a whole sequence on the Sequence Grid.** The grid's lower-right knob has a third position, past
  A-D: its buttons read CUT, COPY, PSTE and CLR. Select a sequence and press COPY (or CUT, which empties the cell as CLR
  does and takes its name and color along), select another cell, press PSTE: it becomes that sequence, all four
  patterns with their notes, its settings, name and color. Whether the cell was playing stays as it was. UNDO (on the
  knob's first position) undoes the paste or the cut. PSTE lights while the clipboard holds a sequence. On this page a
  tap on a cell only selects it; it never starts or stops a sequence. The clipboard is empty after every start and keeps
  its sequence through screen changes and project loads, so you can paste into another project. The piano roll's own
  Cut / Copy / Paste Seq still copy one pattern, as on stock.
  - A fast turn of the knob all the way right now lands on this page, not on A-D: A-D is one position back.
  - The first COPY or CUT after a start sets aside about 8 KB of memory until the next restart. If the Blackbox is
    short of memory then, or busy loading or saving, that first press does nothing; press again later.
  - It needs `BBEXTRA.BIN`: without it the knob has its stock two positions.
- **EUCLID sequences.** The piano roll's mode button (PADS) opens a list in a new order: PADS, KEYS, EUCLID and MOD
  in one column, MIDI to the right of PADS. EUCLID is a PADS sequence drawn as rings, one per pad that has steps (pad 1
  innermost) plus the pad you are editing, with step 1 at the top and a hand on the step that plays.
  - **Top-left knob:** the pad (ring) to edit, 1 to 16.
  - **Top-right knob:** its rhythm: Off, then E(1,16) to E(16,16) for 16 steps (the hits spread as evenly as they can),
    with named rhythms such as Tresillo, Cinquillo or Bossanova after the one with the same number of hits when they fit
    the Step Count.
  - **Bottom-left knob:** rotates the ring one step a detent.
  - **Bottom-right knob:** moves the step cursor (the white circle) around the ring.
  - **Tap** a dot to switch that step on or off (its ring becomes the one you edit), or tap the `Step N: on/off` line
    on the right to switch the cursor's step.
  - **EDIT > Circle On / Circle Off** (where PADS has Fold Scale) shows or hides the other rings' guide circles. It is
    saved with the sequence.
  The steps are ordinary PADS notes, so the sequence plays, records, undoes, copies and saves as a PADS sequence, and
  sounds exactly as one. Since 2.6 an edit made while it plays (a knob or a tap) goes to the engine note by note, as
  the PADS roll's edits do, so the sequence plays on: nothing that sounds stops, cuts or restarts, and a changed step
  plays when its turn comes. With Step Mode on, a step switched on between the playhead and the next note waits for
  the next pass, as a note placed there on the PADS roll does. Switching between PADS and EUCLID keeps the notes; the
  first top-right turn on a ring rewrites that pad's steps, and UNDO on the Sequence Grid brings them back. When a
  pattern can't take more notes, the change isn't made and `FULL` shows. The Seq tab's mode row reads PADS for a
  EUCLID sequence. It needs `BBEXTRA.BIN`: without it the list is stock's (PADS, KEYS, MIDI) and a EUCLID sequence
  opens and plays as PADS, keeping its setting in the project.
- **Ratchets** in PADS, KEYS and MIDI sequences. In Step Mode, select a note one step long and turn the top-right knob
  left past its minimum: the note plays 2, then 4, then 8 hits (the most) inside its own step, same pitch and
  velocity, evenly spaced. Turned right it goes back 8, 4, 2, 1, then to stock's 2-step length. Turned while the
  sequence plays, nothing that sounds stops or restarts: the new count plays the next time the step plays. At Step Len
  1/64 the most is 4 hits (a note set to 8 plays 4 there). The note's block shows its hits, split by thin lines. Each
  hit is as long as a note of 1/2, 1/4 or 1/8 of the step would be at the sequence's gate. A chance (PLAY 50 %) or A:B
  condition is decided once for the whole ratchet: on its turn every hit plays, otherwise none, and other notes'
  chances are unchanged. The count is set only in Step Mode, but a ratchet plays with Step Mode off too. On a EUCLID
  sequence, the ring of the pad you are editing marks its ratcheted steps with a small hole in the dot; set the count
  in PADS. UNDO handles the count as it handles the length knob (no UNDO step of its own). MOD sequences have no
  ratchets. A project with no ratchet sounds and saves exactly as before; the count is saved on the note as `value2`.
  Without `BBEXTRA.BIN` a ratcheted note plays as one plain note, the screens are stock's and the count is kept on
  save.
- **Slice Direction** (2.6) on Slicer and ChopShop pads: a `Direction:` row on the POS page, right under `Slice:`,
  sets the direction of the slice `Slice:` names: Forward (the default), Reversed, Glitch or Random. Reversed plays
  the slice backwards and lasts exactly as long as it does forwards; with PlayThru on it carries on backwards into the
  earlier slices. Glitch loops the slice's first 1/32 note at the project tempo (62.5 ms at 120 BPM; it follows the
  pad's pitch, at least 4 ms, never longer than the slice) with a 1 ms fade at each loop point, for as long as the
  slice would have played; the first pass keeps the slice's attack, and Glitch plays without the Stretch model.
  Random picks Forward, Reversed or Glitch, one chance in three, each time the slice starts, and never touches the
  dice behind PLAY % and A:B. The Fidelity machine modes keep their color in every direction. An edit made while the
  pad plays never cuts it: the new direction plays the next time that slice starts (a step, a ratchet hit or a Note
  Repeat hit). Directions belong to the slice number (a new chop doesn't move them) and are saved with the project
  (`slicedir0` to `slicedir7`), only on pads where a slice is not Forward. Forward plays exactly as before, and a
  project left on Forward sounds and saves exactly as before. On the Waveform screen a Reversed slice is drawn
  mirrored, a Glitch slice shows a `G` and a Random one a `?`. A Reversed slice is mirrored whole or not at all: when
  some of its columns can't be (zoomed in deep, a long slice whose mirror centre is far off screen), the whole slice
  is drawn Forward with an `R` at its first column on screen until you scroll or zoom out. Since 2.11 the row has the
  "..." box of the next item. Without `BBEXTRA.BIN` there is no row and every slice plays Forward; a
  project saved there loses its Directions.
- **Reverse you can play** (2.11), on the POS page of Sample, Granular and Clip pads. The Reverse row has the three "..." slots
  of a knob: INFO on it opens its MOD page, with every source of the list below, Amount and Learn. The slots are added
  up: from 1 (one step of a CC's 127) Reverse is On, from -1 it is Off, and in between the row itself decides. So a slot
  with a positive Amount switches Reverse on, and one with a negative Amount switches off a row that is On.
  - A note picks its side when it starts: On starts it at its End, backwards. An LFO that starts again with the note is often
    at 0 there: the note starts on the side it is going to. While it sounds it turns round where it
    is, without a click, each time the slots say so: LFO 3 on Random turns a held sample back and forth by itself. Each
    note of a chord follows its own VEL, KEY, ENV and LFO 1.
  - What On means: VEL a note harder than 100, KEY a note above C4 (note 60), PTCH bent up, MODW and MOD SEQ 1 and up, an
    LFO its upper half, ENV as long as the note is heard, EXP1, EXP2, PUMP and LINR from their pad's hit until their curve
    is over, LIVE REC what you played. (At Amount 100 %; a smaller Amount asks for more: MODW at 50 % is On from 2.)
  - A MIDI CC moves the row, as on the other knobs: 0 is Off, 1 and up On; a negative Amount turns it round (127 Off, the
    rest On). MIDI Vol and MIDI Pan slots do the same.
  - Turning the row by hand now turns the notes that sound too. Until 2.10 it was for the next note, and with Loop Mode
    None it cut the one that played.
  - With Loop Mode None a note that turns ends when it comes to Start, or to the End. To go back and forth for as long as
    you hold it, set Loop Mode to Forward or Bidirect.
  - A Clip pad has a Reverse row now, right after Loop Mode. Turned On while it plays, the clip goes back from where it is;
    turned Off, it is again where it would be without it, so it never leaves the beat. Going back past its Start it goes on
    from its end. A clip that starts On plays from its end to its Start. Every Stretch mode, Sync, Start and Length, Loop
    Mode, Launch Quant and Fidelity work with it. The row is Off in every older project: a Clip pad that was a Sample pad
    with Reverse On plays forwards, as it always did.
  - On a Slicer or ChopShop pad the same slots are on the Direction row. A slice that starts while they say On is Reversed,
    else it plays the Direction it has (Glitch and Random too), whole, also a slice Play Thru goes on to; turned inside a
    slice (after its first 10 ms) it goes back from where it is, as a Clip does, and Off brings the slice back where it would
    be. A CC there moves no row, it is heard only. A LIVE REC take
    on it records the row turned to Reversed and back by hand.
  - Saved with the project and in a `.clip`, with UNDO, copy and paste of the pad. A project without such a slot sounds
    as before, bit for bit, and costs nothing more. With one: about 350 instructions an audio block for a Sample or Granular
    pad that plays a note (0.03 %); for a Clip or Slicer pad 600 forwards, 1,100 to 3,900 backwards (0.1 to 0.4 %), and up to 19,000
    (1.8 %) in the two blocks of a turn.
- **The modulation Source list** (2.7, by request): none, VEL, CC, LFO, LFO2, LFO3, MOD SEQ, LIVE REC, PTCH, KEY, MODW,
  MVOL, MPAN, ENV, EXP1, EXP2, PUMP, LINR. `MOD SEQ` is the sequence source (`SEQ` before 2.7), `LIVE REC` the take
  source (`LREC` before 2.7). The MOD pages of Main+'s settings (2.9) and of Reverse and Direction (2.11) have the whole
  list. LIVE REC is listed on a pad's MOD page and on its FX 1 to FX 4 send pages only; a
  sequence's own MOD page, and every list without `BBEXTRA.BIN`, is the same list without it. The Delay and Reverb
  cells list none, CC, MOD SEQ, PTCH, MODW, MVOL, MPAN. Since 2.12 all these lists but a sequence's end with MAC1, MAC2,
  MAC3, MAC4 (Macros, below). Only the names and the order change: a slot keeps its source
  and preset.xml its name, so every project opens, looks and sounds as before.
- **LIVE REC** (2.6; free takes since 2.7): record what your hand does to a knob, and play it back exactly. A new
  Source, `LIVE REC` (`LREC` before 2.7), after MOD SEQ in the Source list on a pad's MOD page and on the FX 1 to FX 4
  `...` send pages. Pick it
  on a slot: its Amount goes to +100 % if it was 0, a `Take:` row shows under it (Empty, Armed, Rec, the take's length
  such as `12.4 s`, 1 loop / 2 loops for a 2.6 take, or No lane; its other choice, Clear, empties the take), and the
  slot's lane is set aside (2.7: turning the Source list on past LIVE REC to another source puts the Amount back and
  leaves nothing set aside). Press REC while playing: the take starts in that very instant. Turn the knob, or move
  the MIDI controller of a CC slot on the same parameter: the slot's small box beside the knob on the pad's screen
  turns red and every change is recorded at its time (real time, 2.67 ms steps; on an FX send its fader, whether the
  pad sounds at that moment or not). Press REC again (or STOP): the take
  ends there and plays at once from its start, looping over exactly the time between your two presses, without a
  seam. REC pressed while stopped arms the take (the box outlined red); it starts exactly when you press PLAY. PLAY
  restarts every take from its beginning; stopped, the knob alone. A take follows no tempo (seconds, not beats): the
  parameter goes through exactly the values your hand gave it (0 turned to +2 replays 0 to +2). On screen the take
  moves the knob's grey needle (below), while the white needle and the number stay on the knob's setting; a value shown
  without a needle (Pan on Conf, Start, Length, Loop Start, Loop End, a Slicer or ChopShop pad's Slice, the Waveform
  screen's knobs, the Mixer's Level) shows, in cyan, the value the pad plays from the take (2.6 showed the setting and the
  take added up).
  LFOs, MOD SEQ and the envelope on the same parameter still
  add on top, live. Your hand always wins: touch the knob or move its CC while a take plays and the parameter follows
  you at once; the take comes back at its next start (in the first 128 ms after a take ends or PLAY, a hand still
  settling does not stop it). Takes of 2.6 (one or two whole loops) load, play locked to their loops and save exactly
  as in 2.6.
  Recording again replaces the take of each LIVE REC knob you move during the new take; the others keep theirs (no
  overdub). Takes are saved with the project (in the slot's `src`) and come back exactly. REC keeps its own job:
  notes played on the pads or over MIDI during a take go into the selected sequence, as always. A project without
  LIVE REC sounds, looks and saves exactly as before. It needs `BBEXTRA.BIN`: without it the Source list has no LIVE
  REC, a LIVE REC slot loads as none, and a project saved there loses its takes.
- **Live Mode** (from upstream pull request #31): a `Live Mode:` row on TOOLS > MIDI, after USB Dev Out, Off or On,
  saved with the other TOOLS settings. On: notes on the MIDI Seq channel play the pad selected on the Pads screen,
  chromatically and with their velocity, the way the Keys screen plays it, instead of going into the selected sequence.
  Touch another pad and the keyboard follows. A held key keeps playing the pad it started until you let go, even if you
  pick another pad, switch Live Mode off or change MIDI Seq meanwhile. Other channels (Global In, a pad's own MIDI In)
  work as before, and Off is JOEBOX 2's MIDI. It needs `BBEXTRA.BIN`: without it the row reads `---`.
- **Macros: `MAC1` to `MAC4`** (2.12): four knobs of the project, 0 to 100 %, that each move as many settings as you like.
  - Give a setting to a macro: open its MOD page as for an LFO (pick the knob, INFO), turn Source to the end of the list, `MAC1`,
    and set the Amount. It works on a pad's settings (Main, LFO, Main+, Pitch, Reverse...), its FX 1 to FX 4 sends, and the
    settings of the Delay, the Reverb, FX 3 and FX 4. The setting stays where its knob is while the macro is at 0 %, and goes up by the
    Amount as the macro goes to 100 % (down with a negative one). Several macros, or a macro and an LFO, on one setting add up.
  - Turn them: press MIX twice for **Mute**, three times for **Solo**. The four bars at the sides are the macros: MAC1 left above,
    MAC2 left below, MAC3 right above, MAC4 right below. Drag a bar to set its macro. Tap a bar: the bars light up and the four
    knobs turn the four macros; tap again and the knobs are Level and Pan again. The choice holds until power-off. The
    pads, the needles and the plain Mixer are as before.
  - Let something else turn them: `...` at the foot of a bar opens that macro's own MOD page, three slots as everywhere.
    - **CC** (or Learn, then move the controller): CC 0 to 127 is the macro from 0 to 100 %.
    - **LFO** (2.13): the macro has an LFO of its own. `...` at the end of that row opens its page: Wave, Rate, Trig, Offset, the waves and
      rates of a pad's LFO. Trig: Free runs on, Retrig starts over at PLAY, Once does one cycle from PLAY and stays at its end. It starts
      on Sine+, one bar. The three slots share the one LFO.
    - **MOD SEQ**: the steps of a MOD sequence.
    - **LIVE REC** (2.13): press REC, turn the knob, drag the bar or move the CC, press REC again: the macro repeats the move, on its own
      `Take:`. Moved by hand while it plays, it is yours until the take's next start.
    - **SCRIPT** (2.13): [your own](#script-write-your-own-modulation).
    - **EXP1, EXP2, PUMP, LINR** (2.13): the four duckers' curves, struck by the pad that the `Pad:` row says.

    All but the CC and the take are added to where the knob is. A grey line in the bar shows where the macro is.
  - See what a macro moves: `List` at the top right of its MOD page (`...` at the foot of its bar) shows every setting that follows it,
    pad by pad, then the Delay, the Reverb, FX 3 and FX 4, with its Amount. An encoder scrolls, the button at the top right shows the next
    macro, `List` or BACK returns. It only shows: a setting's Amount is changed on that setting's own MOD page.
  - A macro glides to its new place in about 25 ms, so the steps of a CC are not heard. With no macro in use nothing runs and nothing
    changes; a slot on a macro at 0 % costs what any slot costs, and a macro that is up costs what an LFO on those settings costs.
  - The four values and their CCs are saved with the project; the slots with the pad (also in `.clip`, `.clipgrp`, `.fx1` to `.fx4`
    files, COPY, PASTE and UNDO). It needs `BBEXTRA.BIN`: without it no list has the four and the bars are not there.
- **SCRIPT: write your own modulation** (2.13): a file of a few lines, TypeScript or JavaScript, in `\Scripts` on the card, is a source like
  an LFO: `SCRIPT` in the Source list. It knows the beat, the tempo and the sound of its pad. See
  [SCRIPT](#script-write-your-own-modulation).
- **Granular pads: every knob moves, Freeze, Scan and Gran+** (2.12). The six knobs of the Gran page are where they were.
  - **All of them can be modulated**: Grain Size, Density, Scatter, Window and Pan Rnd have the three "..." slots Speed had, with every
    source of a pad: LFO, LFO2, LFO3, ENV, VEL, KEY, MOD SEQ, LIVE REC, MODW, PTCH, the macros, another pad's envelope... A CC turns the knob itself.
    An LFO on Density goes from single grains to a cloud; a MOD SEQ on Grain Size changes the texture step by step.
  - **FREEZE** (the page's seventh knob) slows the playhead down to a stop at 100 %: the grains go on, on the same spot of the sample.
  - **SCAN** (the eighth) moves the spot the grains are read from, over what Start and Length leave of the sample. Freeze at 100 %, then
    play the sample by hand with Scan, or give Scan an LFO or a MOD SEQ. On a long sample the grains wait for the card where they are,
    so a fast Scan is a little coarser there, never silent.
  - **Gran+**: press the Gran tab again for five more knobs, and again to go back. **PITCHRND**: each grain up or down at random, up to an
    octave. **SCALE**: the notes those grains may take: Free, Semi, Octave, Fifths, Major, Minor, Penta, Shimmer (only up, by octaves).
    **LEVELRND**: some grains quieter. **SPACERND**: grains that come late, a looser rhythm. **GLIDE**: Scan slides to its new place
    in up to a second. All five have their "..." slots too.
  - A turn of a knob is heard on the next grain and never cuts the sound. On a pad that uses any of this, Density and Grain Size answer at
    once too (a sparse cloud could take three seconds before). A pad that uses none of it sounds as in 2.11 and costs a little less.
  - Saved with the pad, in the project and in `.clip`, `.clipgrp`; COPY, PASTE and UNDO take them. It needs `BBEXTRA.BIN`: without it
    the page has its six knobs.
- **Clip Speed** (2.12): a `Speed:` row on a Clip pad's POS page, right under Stretch: x1/4, x1/3, x1/2, x2/3, x3/4, x1, x3/2, x2, x3, x4.
  - A break at half time, a pad four times slower under the beat, a loop at double time for a fill. The clip stays on the beat: at x1/2 a
    one-bar loop lasts exactly two bars, at x2/3 a bar and a half.
  - Stretch says how it sounds. **Stock** is a tape: slower is lower (x1/2 is an octave down). **Smooth, Keyframe, Cyclic and Texture** keep
    the pitch, and Pitch goes on doing its own job.
  - Turn it while the clip plays: you hear it at once, the sound does not stop, and the clip lands where it would be if it had played at that
    speed since the start of its bar. Back at x1 it is on the beat as before.
  - It works with every Sync, Start and Length, Beat Count, Launch Quant, Loop Mode and Reverse. A Song's section waits for the clip's real length.
- **Texture, a fifth Stretch** (2.12), on Clip pads and on Slicer pads with Sync on, as the others: the clip becomes a cloud of short grains, two at a time, that keeps the pitch and
  goes at the clip's tempo and Speed. Two more rows open under Stretch: **Grain Size**, 10 to 200 ms (60), and **Scatter**, 0 to 100 % (20 %): how
  far from its place each grain may start. Long grains with a lot of Scatter blur a loop into a pad; short ones buzz and stutter; at Speed x1/4 a
  drum break becomes a drone. Scatter 0 at the clip's own tempo is the clip itself. Both rows are heard on the next grain. It costs the
  processor what Cyclic does, a quarter of Smooth.
  - **Grain Size and Scatter can be modulated**: each has the three "..." slots Reverse has, with every source (velocity, key, envelope, the
    three LFOs, wheel, bend, MAC1 to MAC4, MOD SEQ, LIVE REC, another pad's envelope) and a CC with Learn. The box shows which slots are
    set; the wheel, the bend or a LIVE REC take on one writes the value you hear in cyan. A grain keeps the size and place it was born with, so nothing clicks:
    an LFO on Grain Size goes from a buzz to a blur, a MOD SEQ on Scatter smears one step out of four.
  - Speed, Texture and its two rows are saved with the pad, in the project and in `.clip`, `.clipgrp`; COPY, PASTE and UNDO take them. A pad
    that uses none sounds and costs what it did. It needs `BBEXTRA.BIN`: without it there is no Speed row and Stretch is Stock.
- **PGM Out** (2.12): a project recalls its sound on the synth you play it with. Two rows on TOOLS > MIDI, after Live Mode:
  `PGM Out:` Off or a program, 1 to 128, and `PGM Ch:` 1 to 16. The Blackbox sends that MIDI Program Change once when the
  project loads (if it is not the one it sent last), once after power-on, and once when you turn either row: the value the
  knob rests on, 0.2 s after its last step, so a fast turn does not make the synth load every sound on the way. One step
  away and back sends it again. It goes out of the two MIDI jacks, and with USB Dev Out on to the USB-A jack and to the
  computer too, whatever the MIDI Out row says (its Thru settings stop the Blackbox's notes and clock, not this). Both
  are saved with the project, not with the TOOLS settings: a project without them reads Off, and sends nothing. It needs `BBEXTRA.BIN`.
- **Insert and Input on Granular pads** (2.12): a Granular pad's Conf page has the two rows the other pads have, under
  Saturation. The grains go through the Phaser, the Flanger, the Gate or Transnt (INFO on the row opens the knobs), and the
  audio input plays through the pad, with the grains or alone. Same sound and same processor time as on a Sample pad, and
  saved the same way. With both Off the pad sounds and costs what it did. A Sample pad with an insert that was switched to
  Granular kept the insert, with no row to see it: now it is there.
- **Input on In 1+2 is stereo on every pad** (2.12): In 1 on the left, In 2 on the right, with no note, under a mono WAV and
  under a stereo one, on every kind of pad. It was so only while something stereo sounded on the pad: else In 1 played on
  both sides and In 2 was lost. A mono WAV under it stays in the middle, at its level. Going from one source to another
  fades over one audio block instead of a click. In 1, In 2 and Off sound and cost what they did on every pad but Clip and
  Slicer ones (next entry). It needs `BBEXTRA.BIN`: without it In 1+2 is as before.
- **The input on Clip and Slicer pads: once, not twice** (2.12). While such a pad's clip or slice played, the input went in it
  twice and its insert ran twice: the input was 6 dB louder than with the clip stopped, a Phaser or a Flanger swept at twice its
  Rate and buzzed. Now the input keeps one level, clip playing or not, the insert runs once at the Rate you set, and the input never
  clicks as a clip starts, ends or is choked. **While a clip plays the input is 6 dB lower than in 2.11**: if you had set the input's
  gain by ear around that, turn it up (a pad's Level and Pan never act on the live input, as before). It saves processor time while
  the clip plays. MUTE pressed while a clip plays fades the input out over a block instead of cutting it.
  Input Off sounds as it did. Without `BBEXTRA.BIN` the input is still doubled under a playing clip, as in 2.11.
- **Pack keeps every LIVE REC take** (2.13). Packing a project with samples to copy could lose takes when the open project and the
  packed one had more than 16 between them (the open one packed: more than 8), and left no room for new ones until the next load. Now
  each take goes through as it is, whatever is open.
- **A long MOD page stays where you scrolled it** (2.13) when a source is changed or a row under it opens. Before, it jumped back.
- **Outlined Waveform labels** (from upstream pull request #9): the four corner knob labels on the Waveform screen
  (Start, End, Beats, BPM and the like) are white with a black edge, in every pad mode, so they read on the waveform and
  on the background alike. Always on with `BBEXTRA.BIN`; without it they stay stock grey.
- **FX screen: the grid first, and modulation on the sends.** The FX button now steps the FX grid (each pad's FX 1 /
  FX 2 sends) -> the grid's FX 3 / FX 4 page -> the XY page (Repeater / Crusher) -> EQ, and from any other screen it
  opens the grid first. Under FX 1
  and FX 2 a `...` button opens the picked pad's MOD page for that send (with no pad picked it does nothing): Source
  LFO 1, 2 or 3 or a MIDI CC, Amount and Learn, saved with the project as any of the pad's modulation is. An LFO or a
  MOD SEQ moves the send along its bar by Amount, from where the fader stands: Amount 50 % with the LFO / step at its top
  is half the bar, so from 0 it reaches the middle and from 50 % the top; slots add up, a negative Amount pushes down,
  and a fader at 0 opens too (2.7; on FX 1-4; up to 32 MOD SEQ slots on sends, 8 before 2.7; a send's LIVE REC take
  plays at fader 0 too); LFO 1 is the pad's own (on a Sample or Multi pad, its newest note's). A CC moves the
  fader itself (CC 0..127 -> 0..100 %): the grid's send bar and the saved value follow it, and a fader moved by hand
  stays until the CC moves again. Other sources do nothing on a send. Without `BBEXTRA.BIN` the FX button, the grid
  and the sends are stock's.
- **FX 3 (crusher) and FX 4 (flanger).** The grid's second page: with a pad picked, the top knobs set its FX 3 / FX 4
  sends; INFO on a box opens CRUSHER / FLANGER (four knobs). Wet only, into Out 1 before the master EQ; sends default
  to 0 (the sound is unchanged). The same `...` buttons, on this page, open the picked pad's MOD page for its FX 3 / FX 4
  send ("MOD: FX3 Send" / "MOD: FX4 Send"), with the same LFO, CC and Learn as FX 1 / FX 2; BACK comes back to this
  page. Saved with the project as `<modsource dest="fx3send">` / `dest="fx4send"`; without `BBEXTRA.BIN` they do nothing.
  Their knob screens have the OUT tab too (CRSH OUT / FLNG OUT: Level, Low Cut, Output, Hi Cut, as on the delay), at
  0 dB, Off, Out 1 and Off by default, so older projects sound the same. Their knobs follow MIDI CC mod slots as the
  Delay's and Reverb's do (LFO slots move neither, as in stock).
- **Hi Cut on the Reverb, the Delay, FX3 and FX4**: 500 Hz to 12 kHz in third octaves, then Off (the default). In one
  place for every effect and Type: the 4th knob of the OUT page (RVB OUT, DLY OUT, CRSH OUT, FLNG OUT), next to Low
  Cut. Saved as `fxouthicut`.
- **EQ points**: a new project has the 4 stock points; "+" adds up to 60, "-" removes down to 2 (the count shows as
  "n/60"). Points 5-60 are saved as `<eqpoint>`, removed stock points as `<eqgone>`, which stock 3.1.9 skips.
- **Touch to load**: tap a name in the sample browser to open a folder or load a sample (on lift, if the finger moved
  8 px or less), through the Load button's own path.
- **A MIDI CC turns the knob itself, over its whole range** (2.7, by request). A CC slot on a pad's knob is no longer
  added to the knob: CC 0 is the knob's minimum, 64 its centre (0 dB on Level, 0 on Filter, Pitch and Pan, the middle
  elsewhere), 127 its maximum. The slot's Amount gives the direction only (a negative one reverses it). The knob, its
  number, the save and LIVE REC follow as if a hand turned it; a knob turned by hand stays until the controller moves
  again, then jumps to it. It works on Level, Filter, Pitch (whole semitones), Res, Pan, Attack, Decay, Release, LFO Rate
  and Depth, a Granular pad's Speed, the Wavetable and Oscillator knobs, Start, Length, Loop Start and Loop End of a
  Sample or Granular pad (from 0 to the end of the sample; each loop point stops at the other), Slice and Slice Seq of a
  Slicer or ChopShop pad (Slice from the first slice to the last, 64 the middle one; it follows when slices are added or
  removed), the Reverse of a Sample, Granular or Clip pad (2.11: 0 Off, 1 and up On) and a sequence's Step Len and Step Count (1 to 256, 1 to 64 on a EUCLID sequence). MIDI Vol and MIDI Pan slots do the same with CC 7 and CC 10 of the
  pad's MIDI In channel. Stock gives every pad such a slot on Level and on Pan: with a MIDI In set, a CC 7 or CC 10 on that
  channel moves that pad's Level or Pan, and the project saves it (set these slots to none to avoid it). A sequence's Transpose has
  no knob to move: its CC transposes from -48 semitones (0) through none (64) to +47 (127) at Amount 100 %, less with a
  smaller Amount. As before: Mod
  Wheel and Pitch bend (added to the knob), the CC of the FX 1 to FX 4 sends (it moves the fader) and of the Delay,
  Reverb, FX3 and FX4 knobs (added to the knob). Without `BBEXTRA.BIN` every CC is added to the knob, as in stock.
- **The screen shows what a MIDI controller plays.** Where a controller is added to the knob (Mod Wheel and Pitch bend
  on a pad; a CC slot on the Delay's, the Reverb's, FX3's and FX4's knobs), the knob shows what is played: the needle and
  the number follow the controller, the number in cyan while it differs from the knob's own setting, which a small orange
  dot marks. Turning the knob starts from its setting, so nothing jumps. The sound is unchanged, and LFOs are not shown
  this way (they move the grey needle, below). It is on a pad's editing screen (the Main, LFO and LFO+ knobs, and list
  rows such as Pan on Conf), the Pos page (Start, Length, Loop Start, Loop End, Slice, and since 2.11 Reverse and
  Direction, whose words are what plays now), the Waveform screen's four knobs, the
  Mixer (Level and Pan) and the four effects' knob pages. Without `BBEXTRA.BIN` the knobs show their settings, as on
  JOEBOX 2.
- **The grey needle: what the pad plays now** (2.7). A knob with a needle that something other than MIDI modulates (LFO
  1 / 2 / 3, MOD SEQ, LIVE REC, ENV, VEL, KEY, EXP1, EXP2, PUMP, LINR) gets a second needle, in grey, at the value the
  engine plays at that moment, every source added up. The white needle, the number and the orange dot stay on the
  knob's setting and what your hand or a MIDI controller does (Pitch bend too, since 2.7). Where both meet, only the
  white one shows. It is on the pad's Main page (Level, Filter, Pitch, Res, Attack, Decay, Release), the LFO page (Rate,
  Depth), a Granular pad's Speed, the Delay's, the Reverb's, FX 3's and FX 4's knobs (MOD SEQ, the macros); the Mixer shows it as a grey Pan marker,
  and the FX grid, with a pad picked, as a grey line across the FX 1 to FX 4 bars where the send plays now. A pad that is
  silent shows its last note, LFO 2 / 3, MOD SEQ and LIVE REC moving on. Values without a needle look as before. The
  sound is unchanged, and without `BBEXTRA.BIN` there is no grey needle.
- **CPU and RAM on the title bar.** The loop box at the top right of every screen shows the load, like `C38% R63%`, in
  the small font of the cell names, updated 4 times a second at most. Both are peaks over the last second (0.75 to
  1 s), not averages. C is the audio engine's load in its worst single block, the figure TOOLS measures (over 100%
  that block did not fit in time: a crackle). R is the share of the memory the firmware has left after start-up that
  was in use at its fullest (a project being loaded and a Wavetable pad's tables take from it; at 100% the unit would
  stop). It does not depend on the card: the red MB figure stock shows is the free
  space on the SD card, not memory. Where the loop's progress fills the box
  the text turns black, so it reads on both. A figure above 80% is drawn red, each on its own (C81% on, R81% on), in
  the red of the MB figure, and a darker red where the progress is under it. Needs `BBEXTRA.BIN`: without it the box
  is the stock one.
  - **TOOLS > Main > `Monitoring:` On / Off** (2.6), the last row after Theme. On (the default) shows the readout; Off
    shows nothing: the box is the stock one, and almost all of the readout's work on the audio side stops. Saved with
    the other TOOLS settings (`settings.tml`, `monitoring`), so it stays after a power cycle. Without `BBEXTRA.BIN` the
    row is not there, and a TOOLS settings save made then forgets an Off: Monitoring is back On once `BBEXTRA.BIN` is.
- **Saved projects stay JOEBOX 2's size.** A color, name, Oscillator or Wavetable setting left at its default is not
  written to `preset.xml` (loading puts the default back), so a project that uses none of them saves exactly as
  JOEBOX 2 saves it, with or without `BBEXTRA.BIN`.

## SCRIPT: write your own modulation

An LFO is a function: give it the beat, it gives back a height. SCRIPT (2.13) lets you write that function.

```ts
// a sine, one wave a beat
export default (audio, clock) => Math.sin(clock.beats * 2 * Math.PI);
```

**Use it**

1. Write the file on your computer, `wobble.ts`, and copy it to `\Scripts` on the card (folders inside it are fine). `.ts` is TypeScript, `.js`
   JavaScript.
2. On the Blackbox open a setting's MOD page (pick the knob, INFO) and turn Source to `SCRIPT`. A `Script:` row opens under it: touch it, or turn
   the top-right knob on it, and the files open. Any knob goes through them, `Load` takes one. It plays from there on; set the Amount.
3. Changed the file? Choose it again: it is read again, and the old one plays until the new one is ready.

It is in the Source list of every setting that has MOD SEQ but a sequence's own: a pad's knobs and its FX sends, the Delay, the Reverb, FX 3, FX 4
and the macros. A project can use 16 different scripts, each on as many knobs as you like (on the FX sends and the macros, scripts and MOD SEQ
share 32 slots).

**The value.** The Blackbox calls your function again and again, up to 375 times a second. What it returns moves the knob: **1 is the slot's
whole Amount up, -1 the whole Amount down, 0 the knob where it is.** You may go further: on Pitch, at Amount 100 %, 1 is 12 semitones, so **-4 is 48
semitones down** (`drop48.ts`). Something that is not a number (0 / 0) is left out, and the last value stays.

**`clock`**, where the music is:

| | |
|---|---|
| `clock.beats` | beats since Play, with the fraction: 4.5 is the middle of the 5th beat. Below 0 in a lead-in |
| `clock.bars`, `clock.steps` | the same in bars of 4 beats, and in sixteenths |
| `clock.playing` | `true` while the sequencer plays. Stopped, `beats` goes on at the tempo |
| `clock.tempo`, `clock.seconds` | BPM; seconds since Play |
| `clock.block`, `clock.rate` | the time from one call to the next, in beats; 48000 |
| `clock.wait(beats)` | in an `async` function: `await clock.wait(0.5)` |

`beats % 4` is the place in the bar. Before beat 0 it is negative: `((beats % 4) + 4) % 4` is right everywhere.

**`audio`**, the sound of the pad, left and right mixed, before its FX, one block (2.7 ms) late:

| | |
|---|---|
| `audio.level`, `audio.peak` | how loud it is, how high its highest peak, 0 to 1 |
| `audio.points(16)` | the peaks of its 8, 16 or 32 parts |
| `audio.samples()` | all 128 samples, -1 to 1 |

On the settings of an FX and of a macro there is no pad: `audio` is silence there.

**The language.** Everything modern code is made of: functions kept and passed on, arrays with `map`, `filter`, `sort` and the others, objects, classes,
text, `Map` and `Set`, `try`, `async`, `setTimeout` and `setInterval`, `Math`, and all of TypeScript's types, which are only read over: check them in your
editor. `import { clamp } from "./shapes"` takes functions from another file. What is outside your function runs once, as the script
loads; a variable there keeps its value from call to call, for each pad on its own.

Not there: the web and the computer (no `fetch`, no files, no `window`), regular expressions, `JSON`, `Date`, `Symbol`, `eval`, generators
(`function*`), decorators, big integers, `import()`: the box names the one it met. `console.log` is read and shows nothing. The third argument,
`note`, comes later.

Small differences with a browser: `Math`'s functions are right to about a millionth; a text holds the first 256 characters of Unicode (accents, no
emoji); `sort()` of numbers wants its function, `sort((a, b) => a - b)`, and without one it takes about 128 at most; `Object.freeze` leaves a list
free; an error has no `stack`; `map` and the others take no second argument; a list grows with `push`: writing past its end can stop the script,
and the box says so.

**`async`** is for a curve told in order: `await clock.wait(1)` waits a beat, and waits one after the other stay on the grid. While an `async` function
waits it is not called again and the knob stays; what it returns in the end is the next value. `fill.ts` shows the other way: a score for each bar that
runs beside the function.

**When something is wrong**, a box says so, `shapes.ts line 12: unknown name spede`, a warning sign stands on the Script row, and the slot moves nothing.
Correct the file and choose it again. A script that never ends (`while (true)`) is stopped the same way, and the sound goes on. A missing file is told
too: its slot and its name stay in the project, and it plays again once the file is back.

**Limits**

| | |
|---|---|
| Scripts | 16 different ones a project. A project or a pad that brings a 17th loses that slot, and `16 scripts at most` says so |
| A script | 500 KB with all it imports, 32 files, a path of 127 letters |
| Loading | 5 s a script, from your touch to its first move; then it fails: `long.ts: over 5 s to read`. Only a very big one comes near that: 5 KB are there at once, 500 KB take a second or two, longer while 16 pads play. Nothing is lost: choose it again once the sequencer has stopped |
| One call | 4,000 steps, about one an operation; long texts, lists and sorts count for what they take, so a call never holds the sound up; before the first call, 1,000,000 |
| Memory | numbers, arrays and functions called by name: 1 to 3 KB. Classes, objects, text, `async` ..: about 40 KB for each pad it plays on. While it is read, two to three times the file's size: a very big one may not fit beside a big project (`not enough memory`) |

**What it costs the processor**: an LFO on the clock about 0.25 %, a follower on `audio.level` 0.4 %, a loop over `audio.samples()` 2.7 %. A long script that uses
the clock only is worked out ahead of time: `strange-lfo.ts` is 0.11 %. Scripts that are too heavy together take turns: each is then
called less often, and none is refused. A project without a script costs nothing more.

**Where it is saved.** The project keeps the file's name, not the file: `.clip`, `.seq`, `.clipgrp`, `.seqgrp`, `.fx1` to `.fx4`, COPY, PASTE and UNDO do too. **Pack**
copies the scripts and all they import into the project's folder, beside its samples, with the folders they had
(`\Presets\NAME\Scripts\wobble.ts`), so the folder alone can go to another card; one that has an error or is not there is left out, and that is told. **Save As** takes such
copies along. **Clean** never removes a script. SCRIPT needs `BBEXTRA.BIN`: without it the list does not have it.

**To start from**: [`scripts/`](scripts) in this repository. Copy the `.ts` files to `\Scripts`, and change the numbers at the top of each.

| | |
|---|---|
| `wobble.ts` | a filter LFO with another speed on every beat |
| `follower.ts` | the louder the pad, the higher: an auto wah |
| `drop48.ts` | the pitch falls by 48 semitones at the end of every other bar |
| `strange-lfo.ts` | irregular, never the same bar twice; it imports `shapes.ts` |
| `shapes.ts` | small tools for your own scripts; played by itself, four ways to go up and down, one a beat |
| `bounce.ts` | two balls that bounce faster and faster (a class) |
| `fill.ts` | three calm beats, then a fill (`async`) |

`cyberbox.d.ts` and `tsconfig.json` stay on the computer, beside your scripts: with them a code editor (Visual Studio Code, for one) completes
`clock.` and `audio.` and underlines mistakes before the card goes back into the Blackbox. There you write `(audio: Audio, clock: Clock)`.

## From JOEBOX 2

JOEBOX 2 showed `JOEBOX 2` on TOOLS. It was two files on the card too, `BLACKBOX.bin` and `BBEXTRA.BIN`, and the first
boot restarts itself once while the second file goes in. Coming from JOEBOX 1, copy both files: the second one changed.

New in JOEBOX 2, for chopping and stretching samples:

- **ChopShop, a new pad mode.** Pick ChopShop from a pad's Mode list (it sits between Slicer and Granular). It's a
  Slicer underneath, so a project still opens on stock as a plain Slicer, but it chops the file for you from its
  detected tempo, and every chop lands right at the start of a sound, the way the stock transient Scan does. On the
  POS page, the top three rows are ours:
  - **Chop:** 1/4, 1/2, Beat, 2 Beats or Bar follows the beat grid from beat one, even when the file starts
    mid-beat. Each chop moves to the nearest real hit, and a beat with nothing on it gets no chop. **Find** picks
    64 chops across the track, the loudest, sharpest hits in each part of it. **Random** picks 64 random hits.
    Picking one runs it.
  - **Roll:** turn it either way for a new set of Find or Random chops. A little dice shows it rolling, then how
    many chops it placed.
  - **Tempo:** 1/2, x1 or x2. If the detector read the song at half or double time, set it here and the chops and
    Beat Count follow. It sticks until you load a new sample.
  Entering ChopShop sets Launch Mode to Gate, Sync on and Stretch to Cyclic. Loading a new sample onto a ChopShop pad
  chops it again on its own.
- **Time-stretch models.** On the POS page, under Sync, there's a **Stretch** row: Stock, Smooth, Keyframe,
  Cyclic or, since 2.12, Texture (above). Each one changes how a synced clip gets squeezed or stretched to your project tempo. Stock is the
  Blackbox's own. Smooth is the clean one, Keyframe follows the transients, Cyclic has that chopped sampler color.
  They work inside stock's own sync, so timing stays exactly as stock plays it. It's on Clip pads, on Slicer pads
  with Sync on, and on Clip pads with Sync set to Slice, where each slice gets stretched to the tempo, not just moved.
- **Tempo from a section, on the Waveform screen.** Open a Clip pad's Waveform screen and the four knobs are Start,
  End, Beats and BPM. Mark a section, tell it how many beats are in it, and the clip learns its tempo from that
  section and plays the whole file in sync from Start, even if the file starts in the middle of a beat. Turning BPM
  one click halves or doubles it, for when the count is right but the speed is off.
- **Detect.** Turn Beats down past **Guess** to **Detect** and the Blackbox finds the tempo and beat one for you.
  It takes a few seconds and the answer lands on its own. Nothing runs until you ask, so if you like how stock
  handles your clip, leave it on Guess (BPM shows stock's guess with a `~` in front).
- **Clips play while stopped**, so you can hear what you're marking.
- **The position knobs speed up** the faster you turn them, so you can cross a long file without cranking forever.
- **Chop numbers on the piano roll.** On a Slicer or ChopShop pad the keys on the left show which chop each one
  plays (C2 = 1), all as white keys, so you can read a note straight across to its chop.
- **Fold the piano roll.** Double tap the piano keys: once for only the notes you're using, again for only the notes
  in your scale (set on the Keys grid), again to unfold. It's also in the EDIT menu as Fold Notes / Fold Scale.
- **Pitch knob fixes.** No more dead click or skipped note at the top and bottom of the range, and the piano roll
  goes all the way up to note 127 (stock stops at 96), so high notes get their own rows instead of piling up at the
  top.

New in JOEBOX 2, everything else:


- **Less CPU.** A lot of the mod's DSP moved to the chip's second flash bank and was rebuilt for speed, Confetti
  stops using CPU once nothing has gone into it for a few seconds, and changing the delay Type no longer spikes the
  load. In one test on the test unit, a heavy project went from about one overload a second to about one every minute and a half.
- **TapeScam** as a Master FX type, next to VHS and Prism: tape and VHS emulation by Charles Vestal (MIT), eleven
  settings.
- **Transient shaper** as an insert type ("Transnt"): Attack and Sustain, with three models (Differ, Punch, Smooth).
- **FX OUT page** on the reverb and delay knob screens (the OUT tab): a return Level (-12 to +12 dB, +4 dB by
  default), a Low Cut, and an Output (Out 1, 2 or 3), so a send effect can come back on its own output.
- **Note repeat** on the Pads screen: hold RPT and hold pads, and each pad retriggers on the beat at the division
  you pick. It follows Swing and Groove and records into the sequence.
- **Groove** on TOOLS Main: Stock, MPC-60/3K, Linn/909 or SP-1200 timing for the Swing amount you set.
- **color themes** on TOOLS Main: Stock, Midnight, Blue LCD, Amber VFD.
- **Live meters on the Mixer**: per pad, after the fader.
- **Spectrum on the master EQ screen** (press FX until the EQ shows): the live spectrum of Out 1 behind the EQ curve.
- **Pad numbers** on the pad picker.
- **A JOEBOX boot screen.**
- **Fixed**: saving or packing a big project could freeze for 10 seconds or so and then restart the Blackbox. Saving
  no longer needs the extra memory that ran out. Also the VHS page lost its type knob, which could leave you stuck on
  Prism. Pick the Master FX type on the TOOLS row like before.
- **Fixed**: LFO 2 and LFO 3 kept using a little CPU (about 0.3%) after you took them off every mod slot, until the
  next restart.
- **Fixed**: the pop when a pad's Filter crosses 0 (by hand or from an LFO); the machine Fidelity modes coming out
  grittier on one hit than the next; switching a sequence from Keys to Pads and back no longer loses the notes (stock
  clears all four patterns; now switching back brings them back, as long as nothing was recorded in between).

From JOEBOX 1 (new since 3.1.n then):

- **Live input on a pad**: an "Input" row on a pad's Conf tab (Off, In 1, In 2, In 1+2: In 1 or In 2 on both sides, or
  In 1 on the left and In 2 on the right, since 2.12 whatever plays on the pad). The audio input plays through that pad, so
  it gets the pad's insert, its Saturation, its own filter and delay, its FX sends and the master FX. The pad's Level and
  Pan are its notes' and leave the input as it comes.
  Muting the pad mutes it. Since 2.6, switching Input on fades the line in over one audio block (2.67 ms), and
  switching it Off fades it out over the next one, instead of a click either way; in between it plays exactly as
  before. Without BBEXTRA.BIN it switches as before.
- **An insert effect per pad**: "Insert" on the Conf tab, INFO opens its knobs. Phaser (five models), Flanger
  (four models) or Gate. Sample, Multisample, Clip and Slicer pads, and Granular pads since 2.12.
- **LFO 2 and LFO 3 per pad**, on the LFO+ page (a second press on LFO since 2.9, a tab of its own before): twelve shapes (the stock nine plus two exponential ramps and
  a smooth random), tempo-synced rates from 32 bars to 1/32, Free / Retrig / Once, and a start Offset. They appear
  as LFO2 and LFO3 in the modulation Source list.
- **ENV and KEY as modulation sources**: the pad's own envelope, and key tracking.
- **Master FX slot** on TOOLS: VHS (wow, flutter, saturation, dropouts, noise) or Prism, a four-block multi-effect
  (drive, motion, space, texture; twenty effects). INFO on the row opens the knobs.
- **Delay types**: Motion (the stock delay with tremolo, filter, duck or swell on the repeats), Relapse (a memory
  echo) and Confetti (a granular micro-looper), next to Delay and Munchi.
- **Smash**, a three-band compressor, in the compressor list, and a **master clipper** after the compressor
  (Clean or Diode).
- **Fidelity**: the S950 mode rebuilt from the machine's schematic, S950 Lo and SP 45 added, and the machine modes
  now work on Clip and Slicer pads.
- **Record pre-roll**: TOOLS, Rec, Pre-roll (1, 2, 4 or 8 bars). The loop plays that long before the recording
  starts, so a resampled loop holds its own tails.
- **Rotate a sequence**: in the piano roll's Event editor the top-right knob shifts the whole layer a step at a time.
- **MUTE and SOLO on the Pads screen.**
- **USB on the power jack**: plugged into a computer the Blackbox is a class-compliant USB MIDI device and sends
  its three stereo outputs as six channels of 24-bit 48 kHz audio.
- **Load readout on TOOLS**: average / peak, for example `62/75%`. Over about 100% peak the engine is out of time
  and you will hear it.
- **Fixed**: the naming keyboard's 9 key (3.1.n typed "n").

From 3.1.n and earlier:

- **Solo** in the mixer: MIX cycles Mixer → Mute → Solo. Tap pads to solo them (yellow).
- **Slicer knobs**: on the waveform screen, bottom-left = slice Start, bottom-right = slice End, top-right = Zoom.
- **Ducker**: four modulation Sources (EXP1, EXP2, PUMP, LINR) that fire when their trigger pad plays: pad 1, or
  since 2.7 any pad, picked on the MOD page's **Pad:** row (1 to 16) under the slot's Source. Without `BBEXTRA.BIN`
  there is no Pad row, and a slot on another pad than pad 1 loads as none. Put your kick on the trigger pad, set a negative Amount on another pad's Level, and you have
  sidechain pumping. About 0.65 dB per 1%.
- **Chords on the Keys screen**: top-right knob picks a shape (Tri, 7th, 9th, Su2, Su4, 6th, Ad9, Pwr, Oct, Opn, Shl,
  Qrt, m7, m9, Mj7). In-scale shapes follow the Keys Scale/Root. Chords record into sequences.
- **Note conditions**: the piano roll's PLAY list gains 1:2 … 8:8 ("play the Ath of every B loops").
- **Fidelity** (was Interp): sample-rate crunch plus machine modes SP1200, SP-12, S950, MPC60 and SP Raw, with
  drop-sample pitching.
- **Filter**: 24 dB/oct state-variable filter; drive comes in as Res goes past noon.
- **Saturation** (was Overdrive): soft saturation in place of the hard clip.
- **Master compressor models**: Stock, Glue, Punch, Opto, Squash, Limit, plus a Comp Thresh setting.
- **Reverb Type**: Plate (stock) or Room.
- **Munchi**, a port of the CHOMPI TEMPO granular delay, as a delay type. Since 2.6, changing Width while the
  repeats sound glides the stereo spread to its new value, as a delay time change does, instead of a click.
- **Sequencer fix**: a note added just ahead of the playhead plays on that pass.

### Known issues

New in CYBERBOX:

- Each wavetable a pad plays takes 163 KB of the Blackbox's working memory, from when a pad first plays it until the
  next project load, settings load, Pack, Clean, Save As, or Save that also exports an Ableton Live set (any number of
  pads can share one; a pad switched to another wavetable reuses that memory). At most 5 different ones fit at once
  beside the memory a project load needs. One more waits, silent, until a pad lets one go.
- A wavetable is drawn when a pad first uses it, over about 40 to 50 screen frames (a second or so); a note played before it is
  ready is silent. Before a project load, a settings load, Pack, Clean, Save As, or a Save that also exports an Ableton
  Live set, the Blackbox gets that memory back (those are what use it), so the wavetables are drawn again just after
  one of them. A plain Save keeps them.
- Names: every screen shows a pad's name the way it shows a sample name (two short lines on the Pads screen and the
  FX grid, the first 4 characters on the Mixer, 5 at the top of some pad screens); the title bar and the pad's
  editing screen show more. The keyboard has letters, digits and space.
- A pad with no sample has no name header on its editing screen, so it can't be renamed there yet. An empty Wavetable
  pad shows its wavetable's name (and its wave) instead, an empty Oscillator pad its shape's.
- Oscillator notes with Detune, Sync and FM all on are heavy: at high notes one costs up to about 16 % of the CPU (a
  plain shape about 1 %). A Wavetable note costs about 1.5 %, about 2.5 % with Detune, about 4 % at Unison 5 and 5.5 % at Unison 7. Oscillator and Wavetable notes
  together get about 35 % of the CPU. A new note that would go past that plays lighter for its whole length instead of
  cutting out: an Oscillator note plays its main oscillator and Sub only (no Detune spread, Sync or FM); a Wavetable
  note first plays fewer oscillators (7, then 5, then 3), then drops its Detune spread, and only once Wavetable notes alone pass about 40 %. The notes already sounding keep
  their sound; it is the newest that get lighter. So a big chord of heavy notes high up can sound thinner than the same
  notes played one at a time. The lighter notes still cost something: when so many play that all of them together pass
  about 40 %, the full Oscillator notes go lighter too, one every few milliseconds, until the total is back under it (32
  heavy notes at the top of the keyboard all play the lighter form, about a third of the CPU). Plain shapes never come
  near it. Those figures are the notes' own work: each sounding note also costs about 0.3 % for the pad's envelope,
  filter and mix, and samples and effects come on top, so a heavy project can still overload. Watch the load readout.
- An Oscillator or Wavetable note keeps the settings it started with: turning Shape, Sync or FM changes the next note,
  not the one sounding. Their settings can't be LFO or envelope targets.
- FM at 100 % with a high FM Ratio folds a little of its own top end back into the audio (part of FM's metallic edge;
  held well down, more so on high notes).
- Picking Sample on an Oscillator or Wavetable pad is a full change into Sample: Start 0, Length the whole file, loop
  off, Launch Mode Trigger. Reverse and Loop Fade, which Oscillator and Wavetable turned off, stay off. A multisampled
  pad made Oscillator or Wavetable drops its zones (its first zone's sample stays the pad's). A recording made onto an
  Oscillator or Wavetable pad ends that mode, so the take plays. A sample loaded onto one stays behind it until you
  pick another mode.
- Renaming a sequence from the piano roll can reset the piano roll's undo step.
- Ratchets: at most 24 sound at once across all sequences; past that a ratcheted note plays as one plain note. A hit
  waits one block (2.67 ms) while the engine's message queues are nearly full, and is dropped once it is a step late;
  hits still to come are dropped when the sequence stops or pauses, its pattern changes or its loop jumps back. A
  ratchet with a chance or A:B condition whose first hit finds the engine's queue for pad lights and MIDI out full
  plays only that first hit (on MIDI, where stock drops that note too, nothing). Past 124 ratcheted notes in the
  pattern shown, the extra ones draw plain (they still play), and on 64-step patterns x4 and x8 may show fewer splits.
- Reverse with a slot (2.11): Wavetable, Oscillator and multisampled pads have no Reverse to turn. On a Clip or Slicer pad each
  turn is a fade of 5 ms, so a source that changes more often than that is slowed down to it, and a clip whose file ends in
  silence starts with that silence when it starts On. In a Loop Fade a note going backwards is a little rougher than one going forwards, as stock's own Reverse is
  there. A note can only turn inside its loop: one that is still on its way to Loop Start waits until it is there (turned
  by hand on a pad with no slot, in a project that has never used Main+ or a Reverse slot, it goes on as it was and the
  next one is right). A very fast source turns the sample many times a second and buzzes, and a pedal that trembles
  between 0 and 1 turns it with every step (on MODW, Amount 50 % cures it).
- Macros (2.12): a sequence's settings (Step Len, Transpose...) have no macro in their list. The four names are fixed. A macro has one LFO and
  one take, whatever its three slots say; no pad's ENV, VEL or KEY can turn it. A project opened and saved with 2.12
  loses its scripts' slots and the macros' LFO settings, and there the macros' LFO, takes and duckers stand still; with 2.11 or older it keeps
  the slots on the macros, silent, and loses the macros' values and CCs.
- Granular pads (2.12): a pad has 12 slots in all, as before, so its thirteen grain knobs cannot all have one at the same time; a thirteenth
  slot is not taken, and nothing says so. A Granular pad plays one note at a time whatever its Poly says, as on the original firmware. A
  very first grain far into a long sample can start a few milliseconds late, while the card reads. A project opened and
  saved with 2.11 or older loses Freeze, Scan and the five Gran+ knobs.
- Clip Speed (2.12) is on Clip pads only: a Slicer or ChopShop pad has no Speed row (made one, a Clip keeps its Speed for when it is a Clip
  again). Speed has no "..." button: turn it by hand. x2 to x4 read the card two to four times faster: many long
  clips at x4 together can have gaps on a slow card, as when they are pitched up that far. At x3 and x4 the last instants of the clip are
  under a fade before it loops, as at x1.
- Texture (2.12) blurs attacks, it is made for that: for tight drums use Cyclic or Smooth. Its two rows' slots count in the pad's 12; they
  rest, and stay, while Stretch is on another setting. Grains of 10 ms with a lot of Scatter are about 1 dB
  lower. A project opened with 2.11 or older plays Stock where Texture was, and one saved there loses Speed, Grain Size and Scatter.
- The input on a Clip pad (2.12): turn its Type to Sample while its clip still plays, and strike it before that clip has ended: with
  Saturation or a filter of the pad's own there can be one click when the old clip ends, as in 2.11.
- PGM Out (2.12): the program is sent once, so a synth or a computer that is switched on, plugged in or ready only after the
  project loaded may not have had it: turn the row one step away and back. The rows move one program a step. A project
  saved on a Blackbox without `BBEXTRA.BIN` loses its two values.
- LIVE REC: 16 LIVE REC slots at most hold a take at once, one per parameter (one more, or a second one on the same knob,
  reads `No lane` and does nothing). A take keeps 24,960 changes at most (one per 2.67 ms audio block at most: 66 s of
  a knob moved without a pause, many minutes of ordinary playing), all takes together 32,256; when that runs out, the
  takes of the knobs being re-recorded give up their old takes first, then every take ends there together and REC
  turns off. The first LIVE REC pick (or the first load of a project with LIVE REC) sets aside 68 KB of memory until
  the next restart, the first take 198 KB more (the biggest project that loads is then about 57 KB smaller); with less
  than 64 KB to spare it reads `No lane`, and with no room for the 198 KB a take ends at 384 changes (REC turns off
  there: a take never goes on with changes missing). A project with
  long takes loads with about 12 bytes of memory per change on top of its preset.xml. It works on every pad kind and
  every knob of a pad's MOD page (2.7: on Clip and Slicer pads the take is heard, Slicer's Slice and the LFO's Rate and
  Depth included; a take on the LFO's Rate, free or synced, is heard in the notes already sounding too; Pitch, Start,
  Length, Loop Start and Loop End record the knob's own setting, play it back as the knob would and show the value
  playing, Pitch on its grey needle, the others as a number in cyan, whatever the slot's Amount); it isn't offered
  on the Delay and Reverb cells' knobs, the FX3 / FX4 knobs or a sequence's own MOD page, where a CC slot works. A
  send's take plays with its fader at 0 too (2.7). A 2.6 take keeps the loop length it was recorded on: a later Step Count change doesn't
  stretch it (tempo and Groove follow). A pasted pad gets its own copy of each take within 16 screen frames (well
  under a second) and plays it in step with the original; after that a Clear, a new take or a change on one pad leaves the other's alone. With
  all 16 lanes in use the pasted slot reads `No lane` and plays nothing until one frees (its take is still saved). No
  UNDO step for a take, as for the other slot edits. A playing take costs
  about 210 instructions an audio block (0.02 %), an empty one about 50. A slot just picked LIVE REC, before its first
  REC press, costs about 85 a block (however many there are); nothing once no slot is on LIVE REC.
- CYBERBOX keeps about 18 KB more memory for itself than JOEBOX 2 (each pad's settings got room for the color, the
  name, the Wavetable's and Oscillator's rows and, since 2.6, a Slicer's slice Directions, 4.4 KB; the Waveform view
  keeps its frames), out of the ~1.5 MB left after start-up for loading projects (~1 MB before 2.5: the reverb's
  pre-delay gives back about 460 KB). Loading takes about
  4.5 to 4.7 times a project's `preset.xml` size (the more notes, the more), so the biggest project that loads is
  around 320 KB of `preset.xml` (around 224 KB before 2.5), and about 2 KB less once the Sequence Grid's clipboard has
  been used. A project over the limit is not refused: the Blackbox freezes and restarts
  itself, as stock and JOEBOX 2 do past theirs. A project saved here is no bigger than JOEBOX 2's.
- CYBERBOX adds a little work to stock's own paths even in a project that uses none of it: a few instructions for every
  sample voice in every audio block, about a hundred for each FX send a playing pad mixes, a short check at every note start and on every screen frame, a little more work
  in a full redraw of the Pads screen and the Sequence Grid, a few hundred more
  messages to the engine when a project loads (about 15 more on a Mode change), and slightly more processor
  work when loading (saving now takes less than on JOEBOX 2). The outlined Waveform
  labels take nine draws where stock takes one. Since 2.6, stock's settings lookups pass one more TOOLS setting
  (Monitoring, On or Off): about 14 instructions more every audio block, and a Slicer pad's reads look for a slice
  Direction: about +13 to +35 instructions per read (Stretch models), bit-identical output. Each is small next to what
  the sounds cost.
- Almost everything new needs `BBEXTRA.BIN`: colors, names, Oscillator, Wavetable and their pictures, Live Mode, the
  Sequence Grid's Cut / Copy / Paste, EUCLID sequences, ratchets, slice Directions, LIVE REC, the ducker's Pad row, the outlined Waveform labels, the
  FX screen's page order and send modulation, a CC turning the knob, the CC display, the grey needle, and the title bar's CPU / RAM readout with its
  Monitoring row. Without it the screens look as on JOEBOX 2: the
  Color and Live Mode lists and Oscillator / Wavetable in the Mode list read `---`, no names show and the grid's knob
  has its stock two positions. Nothing is lost: a project opened and saved there keeps its colors, names and
  Oscillator / Wavetable settings, and they come back once the right `BBEXTRA.BIN` is in (but changing an Oscillator
  or Wavetable pad's mode there forgets its Shape or wavetable). Slice Directions, LIVE REC takes and ducker slots
  on pads 2 to 16 are the exception: there every slice plays Forward and those slots do nothing, and a save made there
  drops them. The new Mode list layout
  and the extra memory CYBERBOX keeps for itself stay either way.
- `BBEXTRA.BIN` is now about 390 KB: the first start after copying it takes a second or two longer while the Blackbox
  writes it.

From earlier builds:

- This has run on very few units. If yours does something this list doesn't mention, I want to hear about it.
- The Blackbox only has so much CPU, and the mod lets you spend all of it. Room, Prism and TapeScam are the expensive
  ones. Watch the load readout on TOOLS: it updates when you open TOOLS and shows the average and peak since you last
  looked, so leave TOOLS, play, and come back.
- A note placed very close ahead of the playhead is still sometimes silent.
- Chords need the pad out of Mono Poly Mode (Oscillator and Wavetable pads start at Poly 4).
- Presets saved on an older mod build can come back with a neighbouring Fidelity or delay Type, because those
  lists gained entries. Set them again and save.
- USB on the power jack doesn't work on every unit. On some, that jack's USB data side is dead with any firmware,
  stock included (1010music never used it for data). The Blackbox boots and plays fine, you just don't get USB audio
  and MIDI. If your computer never sees the Blackbox over that jack, it's the unit, not the mod.
- Detect isn't always right. It can land on double or half the tempo (one click on BPM fixes that), and on some
  material it picks something else entirely. Then set Beats yourself. "Fail 3" means it couldn't find a steady tempo
  at all, which is normal on short samples and anything without a beat.
- The Waveform section knobs and Detect are on Clip pads only. Stretch is on Clip and Slicer pads.
- Smooth costs more CPU than the other stretch models. Cyclic and Texture are the light ones when a lot of clips need stretching.
- Polyphonic pads with long releases add up fast: every ringing note is a voice, and Fidelity modes and
  saturation run on each one. Heavy inserts (Phaser) on top of that will overload. Resample if you can.
- ChopShop's Beat and 1/4 to Bar chops stop at 128 slices, the Slicer's limit, so on a long song Beat covers the
  first 128 beats. Bar or Find covers the whole song.
- Relapse with Recall up can play a short piece of its memory a few seconds after everything has gone quiet. That is
  Recall doing its job, but it can sound like a click.

## Install

1. Download **blackbox 3.1.9** from <https://1010music.com/downloads> and unzip it. You need the `BLACKBOX.bin` inside.
2. Patch it, either way:
   - **In your browser:** <https://j3threejay.github.io/blackbox-mod/>. Your file never leaves your computer.
   - **With Python 3:** `python3 apply.py path/to/BLACKBOX.bin` → `out/blackbox-mod-<version>/`
3. Keep the stock `BLACKBOX.bin` somewhere safe. That file is your way back.
4. Copy what the patcher gives you to the **root** of the Blackbox's microSD card. Newer builds are **two files,
   `BLACKBOX.bin` and `BBEXTRA.BIN`, and both have to be there** (the browser patcher hands you a zip with both).
5. Install it the way you install any 1010music firmware update: hold BACK + INFO while powering on, and let go as
   soon as the install screen shows.
6. On a two-file build the Blackbox **restarts itself once**, a second or two into the first boot. That is the
   second file being installed. Leave the card in and the power on until it is back up.
7. TOOLS should show `CYBERBOX`.

### The second file

Much of the mod is too big to fit beside 1010music's firmware: most of its effects and sound processing (Prism, VHS,
TapeScam, the new delay types, Room, Smash and the compressor models, the clipper, the per-pad inserts, the Filter, the
Fidelity modes, the Stretch models, ChopShop's chopping, Detect, the EQ spectrum, the boot screen and more) and nearly
all of CYBERBOX (colors, names, Oscillator, Wavetable and their pictures, Live Mode, the Sequence Grid's Cut / Copy /
Paste, the outlined Waveform labels). The chip has a second block of flash that 1010music's installer never touches,
so the mod keeps that code there and installs it itself from `BBEXTRA.BIN` the first time it starts. The file holds
this project's own code and nothing of 1010music's. You can leave it on the card.

- **`!` in front of the load figures on TOOLS** (for example `!62/75%`) means the second part is not installed or
  does not match this build. The Blackbox still works, as the mod without its second part: what is listed above is
  switched off (the Filter falls back to stock's), everything else works, and the screens CYBERBOX changes look as they
  do on JOEBOX 2 (but for the Mode list's layout).
- **`---` in a list** (Insert, Master FX, delay Type, Reverb Type, the compressor and clipper, Fidelity, Stretch, Color,
  Live Mode, and Oscillator / Wavetable in the Mode list) is the same thing seen from the menus: what belongs there is
  not installed. A preset that uses one keeps its setting and gets it back once it is (colors, names and Oscillator /
  Wavetable settings too). Picking a `---` in the Mode list leaves the pad as it is.
- To fix either: put the `BBEXTRA.BIN` **from the same download** as your `BLACKBOX.bin` in the root of the card and
  power the Blackbox off and on. The two files are a matched pair; one from a different build is ignored.
- If the second part cannot be written, or does not check out on the start after writing it, the mod tries twice and
  then stops trying, leaving it off rather than wearing the flash. Installing any build (with its own `BBEXTRA.BIN`)
  starts the count again.

**To go back to stock:** put the stock `BLACKBOX.bin` on the card and install it the same way. The second part
stays in the chip, unused: stock firmware never looks at it, and it does not touch the unit's calibration.

The patcher checks your file's SHA-256 before it writes anything
(`281ae303d32e5eb52adca7817a648a34e4bd3848017f26673dd9df3905f1341d`) and checks the result afterwards. It only
works on 3.1.9.

## Build from source

Needs `arm-none-eabi-gcc` and Python 3. Put your stock image at `firmware/BLACKBOX-3.1.9.bin` (see
`firmware/README.md`).

```
RELEASE=1 ./build.sh
python3 patch.py solo slice duck chord cond filter cpu od comp seqfix fx2 munchi master fault cave
```

That writes `out/<patchsets>/BLACKBOX.bin` and `out/BBEXTRA.BIN`, byte-identical to the release.
`python3 make_patch.py <image> "CYBERBOX" --extra out/BBEXTRA.BIN` turns the pair into the release patch in `docs/`.
Without `RELEASE=1` you get a test build: a letter for a version, and a raw memory peek / poke over USB for
development. That one can write anywhere in the machine, so it is not in a release.
Either build refuses to link a `BLACKBOX.bin` over 785,651 bytes, the largest image the installer has been seen to take
(one of 785,663 bytes got "Unable to verify"); `test_imagesize.py` checks both.

How it works: the stock image is left as it is, apart from two stretches of stock code that nothing reaches any more
(its preset writer and helpers only it called, replaced since JOEBOX 2 by a writer that streams the file;
`test_deadcode.py` proves nothing calls them), which now hold mod code. New code (`src/`, a folder for each family:
[src/README.md](src/README.md)) is compiled and appended
after it, and a handful of call sites and table entries (`patches/`) are redirected to the new code.

`./check.sh` builds, patches and runs every suite (`tests/*/test_*.py`) under Unicorn (`pip install unicorn capstone numpy scipy`).
The suites are in folders of the same names as the sources'. After a build, one runs alone:
`python3 tests/padfx/test_padfx.py`.
Several of them hold the firmware's DSP against a build of the same C for the computer (`host/build.sh`, written
for macOS). They test the new functions, not a full boot. The first power-on of any build is the real test.

`ghidra/`, `disasm.py`, `findbl.py`, `findref.py` are the helpers used to find things in your own copy of the image.

## What is and isn't in this repository

In it: original source code, patch definitions (addresses and replacement bytes), tools, example scripts for
[SCRIPT](#script-write-your-own-modulation), and MIT-licensed third-party DSP with its notices
([THIRD_PARTY.md](THIRD_PARTY.md)).

Not in it, and please don't add it in issues, pull requests or forks: 1010music's firmware, patched firmware images,
decompiled or disassembled listings of the firmware, and 1010music's manuals or artwork.

## License

MIT for the original work here ([LICENSE](LICENSE)). "1010music" and "Blackbox" are trademarks of 1010music LLC, used
only to say what this mod is for.

If you are from 1010music and have a concern about anything here, open an issue or email justin.joe.dev@gmail.com and
it will be dealt with promptly.
