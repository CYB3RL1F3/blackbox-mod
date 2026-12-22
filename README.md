# blackbox-mod

An unofficial feature mod for the **original 1010music Blackbox** (not the Blackbox 2), built on stock firmware 3.1.9.

> **Not affiliated with, endorsed by, or supported by 1010music.** This repository does not contain 1010music's
> firmware. You supply your own copy, downloaded from 1010music, and patch it yourself. Use at your own risk: this is
> tested on a small number of units, it may misbehave on yours, and running modified firmware may affect your warranty. Don't ask
> 1010music for support on a modded unit; flash stock first.

**Get new builds by email:** sign up at <https://justinjoe.com/blackbox-mod> and I'll send a note when a new build is
out (new FX, fixes). That's all the list is for.

## What it adds (CYBERBOX)

TOOLS shows `CYBERBOX` as the version. Still two files on the card, `BLACKBOX.bin` and `BBEXTRA.BIN`, and both changed:
copy both. Everything from JOEBOX 2 is still here. Nearly everything new lives in the second file: without a matching
`BBEXTRA.BIN` the Blackbox runs as JOEBOX 2 runs without its own (see [The second file](#the-second-file)).

- **Pad and sequence colours.** A `Color:` row on every pad's Conf page and at the bottom of a sequence's Seq tab: Auto (the stock look) or one of 20 colours
  (Red, Crimson, Maroon, Orange, Amber, Gold, Yellow, Lime, Green, Forest, Teal, Sky, Blue, Navy, Violet, Purple,
  Lavender, Magenta, Pink, Brown). The pad or sequence cell is filled with it, in a brighter shade while it plays; the
  selected pad keeps a pink frame, a muted one its red bar. The names on a cell switch between white and dark so they
  stay readable. The colours are the exact ones the screen can show, picked to stay apart from each other. Sequences
  take the same colours, and a sequence's colour belongs to the sequence, whichever of its four patterns is current.
  The drawing lives in the second part of the mod
  (`BBEXTRA.BIN`), like Prism: without it the cells keep the stock look and the Color list reads Auto, with `---` for the
  20 colours (a colour already set stays in the project).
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
    knob is FM: the same settings as the Pos page's rows, saved with the project.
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
    bottom-right knob sets the Position (Pos): the same settings as the Pos page's rows, saved with the project. Both
    screens follow the knobs.
    While a wavetable is still being drawn (just after a pad first plays it), they show no wave yet.
- **Osc and Wavetable buttons on an empty pad.** The screen an empty pad opens (Record / Load) has Osc and Wavetable
  in its top row after Load (1x / Multi and Load are a little narrower and work as before). A tap makes the pad an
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
- **Sustain 0** (Oscillator and Wavetable): any note, whatever its Decay, ends once its envelope has died away in a
  Sustain of 0.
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
  does and takes its name and colour along), select another cell, press PSTE: it becomes that sequence, all four
  patterns with their notes, its settings, name and colour. Whether the cell was playing stays as it was. UNDO (on the
  knob's first position) undoes the paste or the cut. PSTE lights while the clipboard holds a sequence. On this page a
  tap on a cell only selects it; it never starts or stops a sequence. The clipboard is empty after every start and keeps
  its sequence through screen changes and project loads, so you can paste into another project. The piano roll's own
  Cut / Copy / Paste Seq still copy one pattern, as on stock.
  - A fast turn of the knob all the way right now lands on this page, not on A-D: A-D is one position back.
  - The first COPY or CUT after a start sets aside about 8 KB of memory until the next restart. If the Blackbox is
    short of memory then, or busy loading or saving, that first press does nothing; press again later.
  - It needs `BBEXTRA.BIN`: without it the knob has its stock two positions.
- **Live Mode** (from upstream pull request #31): a `Live Mode:` row on TOOLS > MIDI, after USB Dev Out, Off or On,
  saved with the other TOOLS settings. On: notes on the MIDI Seq channel play the pad selected on the Pads screen,
  chromatically and with their velocity, the way the Keys screen plays it, instead of going into the selected sequence.
  Touch another pad and the keyboard follows. A held key keeps playing the pad it started until you let go, even if you
  pick another pad, switch Live Mode off or change MIDI Seq meanwhile. Other channels (Global In, a pad's own MIDI In)
  work as before, and Off is JOEBOX 2's MIDI. It needs `BBEXTRA.BIN`: without it the row reads `---`.
- **Outlined Waveform labels** (from upstream pull request #9): the four corner knob labels on the Waveform screen
  (Start, End, Beats, BPM and the like) are white with a black edge, in every pad mode, so they read on the waveform and
  on the background alike. Always on with `BBEXTRA.BIN`; without it they stay stock grey.
- **FX screen: the grid first, and modulation on the sends.** The FX button now steps the FX grid (each pad's FX 1 /
  FX 2 sends) -> the grid's FX 3 / FX 4 page -> the XY page (Repeater / Crusher) -> EQ, and from any other screen it
  opens the grid first. Under FX 1
  and FX 2 a `...` button opens the picked pad's MOD page for that send (with no pad picked it does nothing): Source
  LFO 1, 2 or 3 or a MIDI CC, Amount and Learn, saved with the project as any of the pad's modulation is. An LFO moves
  the send around its fader by Amount (a fader at 0 stays closed); LFO 1 is the pad's own (on a Sample or Multi pad,
  its newest note's). A CC moves the fader itself (CC 0..127 -> 0..100 %): the grid's send bar and the saved value
  follow it, and a fader moved by hand stays until the CC moves again. Other sources do nothing on a send. Without
  `BBEXTRA.BIN` the FX button, the grid and the sends are stock's.
- **FX 3 (crusher) and FX 4 (flanger).** The grid's second page: with a pad picked, the top knobs set its FX 3 / FX 4
  sends; INFO on a box opens CRUSHER / FLANGER (four knobs). Wet only, into Out 1 before the master EQ; sends default
  to 0 (the sound is unchanged). The same `...` buttons, on this page, open the picked pad's MOD page for its FX 3 / FX 4
  send ("MOD: FX3 Send" / "MOD: FX4 Send"), with the same LFO, CC and Learn as FX 1 / FX 2; BACK comes back to this
  page. Saved with the project as `<modsource dest="fx3send">` / `dest="fx4send"`; without `BBEXTRA.BIN` they do nothing.
- **Reverb Hi Cut**: 500 Hz to 12 kHz in third octaves, then Off (the default). Plate: bottom right of the reverb page;
  Room: the 4th knob of RVB OUT. Saved as `fxouthicut`.
- **EQ points**: a new project has the 4 stock points; "+" adds up to 60, "-" removes down to 2 (the count shows as
  "n/60"). Points 5-60 are saved as `<eqpoint>`, removed stock points as `<eqgone>`, which stock 3.1.9 skips.
- **Touch to load**: tap a name in the sample browser to open a folder or load a sample (on lift, if the finger moved
  8 px or less), through the Load button's own path.
- **The screen shows what a MIDI controller plays.** On a pad's editing screen (the Main, LFO and LFO+ knobs, and list
  rows such as Pan on Conf) and on the Mixer (Level and Pan), a value a MIDI source moves (a CC slot, Mod Wheel, MIDI
  Vol, MIDI Pan) shows what the pad plays: the needle and the number follow the controller, the number in cyan while it
  differs from the knob's own setting, which a small orange dot marks. Turning the knob starts from its setting, so
  nothing jumps. The sound is unchanged, and LFOs are not shown this way. The same goes for the Pos page (Start,
  Length, Loop Start, Loop End), the Waveform screen's four knobs and the Delay and Reverb cells' knobs (CC slots);
  sequences' CC slots are not shown this way yet. Without `BBEXTRA.BIN` the knobs show their settings, as on JOEBOX 2.
- **Saved projects stay JOEBOX 2's size.** A colour, name, Oscillator or Wavetable setting left at its default is not
  written to `preset.xml` (loading puts the default back), so a project that uses none of them saves exactly as
  JOEBOX 2 saves it, with or without `BBEXTRA.BIN`.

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
- **Time-stretch models.** On the POS page, under Sync, there's a **Stretch** row: Stock, Smooth, Keyframe or
  Cyclic. Each one changes how a synced clip gets squeezed or stretched to your project tempo. Stock is the
  Blackbox's own. Smooth is the clean one, Keyframe follows the transients, Cyclic has that chopped sampler colour.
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
- **Colour themes** on TOOLS Main: Stock, Midnight, Blue LCD, Amber VFD.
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

- **Live input on a pad**: an "Input" row on a pad's Conf tab (Off, In 1, In 2, In 1+2). The audio input plays
  through that pad, so it gets the pad's insert, its reverb and delay sends, its level and pan, and the master FX.
  Muting the pad mutes it.
- **An insert effect per pad**: "Insert" on the Conf tab, INFO opens its knobs. Phaser (five models), Flanger
  (four models) or Gate. Sample, Multisample, Clip and Slicer pads.
- **LFO 2 and LFO 3 per pad**, on a new "LFO+" tab: twelve shapes (the stock nine plus two exponential ramps and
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
- **Pad-1 ducker**: four modulation Sources (EXP1, EXP2, PUMP, LINR) that fire when pad 1 plays. Put your kick
  on pad 1, set a negative Amount on another pad's Level, and you have sidechain pumping. About 0.65 dB per 1%.
- **Chords on the Keys screen**: top-right knob picks a shape (Tri, 7th, 9th, Su2, Su4, 6th, Ad9, Pwr, Oct, Opn, Shl,
  Qrt, m7, m9, Mj7). In-scale shapes follow the Keys Scale/Root. Chords record into sequences.
- **Note conditions**: the piano roll's PLAY list gains 1:2 … 8:8 ("play the Ath of every B loops").
- **Fidelity** (was Interp): sample-rate crunch plus machine modes SP1200, SP-12, S950, MPC60 and SP Raw, with
  drop-sample pitching.
- **Filter**: 24 dB/oct state-variable filter; drive comes in as Res goes past noon.
- **Saturation** (was Overdrive): soft saturation in place of the hard clip.
- **Master compressor models**: Stock, Glue, Punch, Opto, Squash, Limit, plus a Comp Thresh setting.
- **Reverb Type**: Plate (stock) or Room.
- **Munchi**, a port of the CHOMPI TEMPO granular delay, as a delay type.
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
- CYBERBOX keeps about 10 KB more memory for itself than JOEBOX 2 (each pad's settings got room for the colour, the
  name and the Wavetable's and Oscillator's rows), out of the ~1 MB left after start-up for loading projects. Loading
  takes about 4.5 to 4.7 times a project's `preset.xml` size (the more notes, the more), so the biggest project that
  loads is about 2 KB of `preset.xml` smaller than on JOEBOX 2 (around 224 KB), and about 2 KB less again once the
  Sequence Grid's clipboard has been used. A project over the limit is not refused: the Blackbox freezes and restarts
  itself, as stock and JOEBOX 2 do past theirs. A project saved here is no bigger than JOEBOX 2's.
- CYBERBOX adds a little work to stock's own paths even in a project that uses none of it: a few instructions for every
  sample voice in every audio block, about a hundred for each FX send a playing pad mixes, a short check at every note start and on every screen frame, a little more work
  in a full redraw of the Pads screen and the Sequence Grid, a few hundred more
  messages to the engine when a project loads (about 15 more on a Mode change), and slightly more processor
  work when loading (saving now takes less than on JOEBOX 2). The outlined Waveform
  labels take nine draws where stock takes one. Each is small next to what the sounds themselves cost.
- Almost everything new needs `BBEXTRA.BIN`: colours, names, Oscillator, Wavetable and their pictures, Live Mode, the
  Sequence Grid's Cut / Copy / Paste, the outlined Waveform labels, the FX screen's page order and send modulation,
  and the CC display. Without it the screens look as on JOEBOX 2: the
  Color and Live Mode lists and Oscillator / Wavetable in the Mode list read `---`, no names show and the grid's knob
  has its stock two positions. Nothing is lost: a project opened and saved there keeps its colours, names and
  Oscillator / Wavetable settings, and they come back once the right `BBEXTRA.BIN` is in (but changing an Oscillator
  or Wavetable pad's mode there forgets its Shape or wavetable). The new Mode list layout
  and the extra memory CYBERBOX keeps for itself stay either way.
- `BBEXTRA.BIN` is now about 164 KB, two of the flash's sectors: the first start after copying it takes a second or two
  longer while the Blackbox writes it.

From earlier builds:

- This has run on very few units. If yours does something this list doesn't mention, I want to hear about it.
- The Blackbox only has so much CPU, and the mod lets you spend all of it. Room, Prism and TapeScam are the expensive
  ones. Watch the load readout on TOOLS: it updates when you open TOOLS and shows the average and peak since you last
  looked, so leave TOOLS, play, and come back.
- LFO 2 / 3, ENV, the insert and Input are not on Granular pads.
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
- Smooth costs more CPU than the other stretch models. Cyclic is the light one when a lot of clips need stretching.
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
all of CYBERBOX (colours, names, Oscillator, Wavetable and their pictures, Live Mode, the Sequence Grid's Cut / Copy /
Paste, the outlined Waveform labels). The chip has a second block of flash that 1010music's installer never touches,
so the mod keeps that code there and installs it itself from `BBEXTRA.BIN` the first time it starts. The file holds
this project's own code and nothing of 1010music's. You can leave it on the card.

- **`!` in front of the load figures on TOOLS** (for example `!62/75%`) means the second part is not installed or
  does not match this build. The Blackbox still works, as the mod without its second part: what is listed above is
  switched off (the Filter falls back to stock's), everything else works, and the screens CYBERBOX changes look as they
  do on JOEBOX 2 (but for the Mode list's layout).
- **`---` in a list** (Insert, Master FX, delay Type, Reverb Type, the compressor and clipper, Fidelity, Stretch, Color,
  Live Mode, and Oscillator / Wavetable in the Mode list) is the same thing seen from the menus: what belongs there is
  not installed. A preset that uses one keeps its setting and gets it back once it is (colours, names and Oscillator /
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
`test_deadcode.py` proves nothing calls them), which now hold mod code. New code (`src/`) is compiled and appended
after it, and a handful of call sites and table entries (`patches/`) are redirected to the new code.

`./check.sh` builds, patches and runs every suite (`test_*.py`) under Unicorn (`pip install unicorn capstone numpy scipy`).
Several of them hold the firmware's DSP against a build of the same C for the computer (`host/build.sh`, written
for macOS). They test the new functions, not a full boot. The first power-on of any build is the real test.

`ghidra/`, `disasm.py`, `findbl.py`, `findref.py` are the helpers used to find things in your own copy of the image.

## What is and isn't in this repository

In it: original source code, patch definitions (addresses and replacement bytes), tools, and MIT-licensed third-party
DSP with its notices ([THIRD_PARTY.md](THIRD_PARTY.md)).

Not in it, and please don't add it in issues, pull requests or forks: 1010music's firmware, patched firmware images,
decompiled or disassembled listings of the firmware, and 1010music's manuals or artwork.

## License

MIT for the original work here ([LICENSE](LICENSE)). "1010music" and "Blackbox" are trademarks of 1010music LLC, used
only to say what this mod is for.

If you are from 1010music and have a concern about anything here, open an issue or email justin.joe.dev@gmail.com and
it will be dealt with promptly.
