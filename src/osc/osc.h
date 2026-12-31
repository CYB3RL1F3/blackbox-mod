/*
 * The Oscillator pad mode's engine (osc_dsp.c, flash bank 2; also built for the Mac by host/build.sh, test_osc.py).
 *
 * Classic analog shapes, drawn band-limited with no table of waves: Saw, Square (pulse width 5..95 %), Triangle, Sine,
 * Noise. A sub-oscillator (a square an octave down), unison (three oscillators, the two outer ones Detune cents either
 * side, spread left / right), hard sync (the heard oscillator at 1.0x..8.0x the note, restarted every note cycle) and
 * simple FM (its phase modulated by a sine at FM Ratio x the note). The note's length is the Decay list shared with the
 * Wavetable (wt.h: 0.1 s .. 60 s, then Hold: no fade, the note never ends by itself - wt_voice.c gives it its end).
 * Leaf code: it calls nothing but wt_decay_ms (wt_dsp.c, bank 2 too), no memset / memcpy, no library.
 */
#ifndef OSC_H
#define OSC_H
#include <stdint.h>
#include "wavetable/wt.h"

/* the Shape row (P_OSC): 0 = not an Oscillator pad */
#define OSC_SAW       1
#define OSC_SQUARE    2
#define OSC_TRIANGLE  3
#define OSC_SINE      4
#define OSC_NOISE     5
#define OSC_SHAPES    5

#define OSC_HOLD        WT_HOLD       /* the Decay step that means Hold (wt.h: 24, the list's last) */
#define OSC_FM_RATIOS   11            /* the FM Ratio list: 0.5 1 1.41 2 3 3.5 4 5 6 7 8 */
#define OSC_SYNC_STEPS  72            /* the Sync list: Off, 1.0x, 1.1x .. 8.0x */
#define OSC_SYNC_X10(i) ((i) > 0 ? (i) + 9 : 0)   /* a Sync list index -> osc_params.sync */

/* A note's settings, in the units the rows store (Sub and FM in %, the rows' per mille / 10). Clamped on use. */
struct osc_params {
    uint8_t shape;        /* OSC_SAW .. OSC_NOISE (anything else plays a Saw) */
    uint8_t width;        /* Square's pulse width, 5..95 % (50 = square) */
    uint8_t sub;          /* sub-oscillator level, 0..100 % */
    uint8_t sync;         /* 0 = off, else the heard oscillator's ratio x 10: 10..80 (1.0x .. 8.0x); OSC_SYNC_X10 */
    uint8_t fm;           /* FM amount 0..100 % (phase modulation index 0..5 rad) */
    uint8_t fm_ratio;     /* index into the FM Ratio list, 0..OSC_FM_RATIOS - 1 */
    uint8_t detune;       /* unison, 0..50 cents: 0 = one oscillator */
    uint8_t r0;
    uint32_t seed;        /* the noise's start (e.g. the voice's start stamp); 0 = a fixed one */
};

/* A voice's state: 48 bytes, no pointers, nothing to free; zeroed memory is a silent, ended voice. The settings live
   in it (osc_note_on copies them in, clamped), so a slot holds this and nothing else of the note. */
struct osc_voice {
    uint32_t ph[3];       /* note phases: centre, below, above (the sync master) */
    uint32_t mod[3];      /* FM modulator phases */
    uint32_t t, dur;      /* samples since the note began; its length (OSC_DUR_HOLD: Hold) */
    uint32_t rng[2];      /* the noise generators (xorshift32), left and right */
    uint8_t shape, width, sub, sync, fm, fm_ratio, detune;
    uint8_t flags;        /* bit 0: the sub-oscillator's half (note cycles of the centre, mod 2) */
};
#define OSC_DUR_HOLD 0xffffffffu

/* Start a note: its settings, and its length from the Decay list (0..23 = 0.1 s .. 60 s, OSC_HOLD = Hold; anything
   past it, a corrupt value too, is 60 s - never Hold). Settings are latched here: wt_voice.c starts every note with
   them and never changes them under a sounding one (osc_set's change is an instant, un-band-limited step). */
void osc_note_on(struct osc_voice *v, const struct osc_params *p, unsigned decay_step);

/* Change a sounding note's settings (Shape, Width, Sub, Sync, FM, Ratio, Detune) without restarting it. Not used on the
   unit (see osc_note_on); the demos' live sweeps. */
void osc_set(struct osc_voice *v, const struct osc_params *p);

/* WRITE n samples of the note into l and r - overwriting them, so wt_voice_read's zeroing loop goes (wt_render adds;
   this uses the two buffers as its own scratch, to keep off the stack) - at `cycles` cycles a sample (frequency / 48000,
   0..0.49), held for the block. r = 0: mono, l only, the two sides' average. After the note's end the samples are 0.
   mode OSC_LITE (wt_voice.c's CPU guard): the centre oscillator alone, with its sub, at its level - no unison sides, no
   sync, no FM; 0 = the note as set.
   Returns 1 once the note has ended (its Decay ran out; never for Hold), else 0: wt_voice_read's answer as it is.
   n: any length. Without FM a note renders the same whatever the blocks (to float rounding); with FM that
   holds for n <= 128, the unit's block (to 0.01 on a rare sample, where the phase crawls over an edge; longer blocks
   drift further, up to 0.1, as the modulator's rotation runs on). Peak: clamped to 0.97 (a narrow pulse with sync
   and unison can reach it without FM; the clamp engages on a rare sample). Stack: about 560 bytes at most (FM), 490
   without (test_oscvoice.py pins the whole reader chain). CPU (Unicorn instructions a sample, one voice): 25..60 for
   one plain oscillator, up to ~1,300 with unison + sync + FM at C6..C8 (about 1,600 M7 cycles, 16 % of the CPU at
   48 kHz; ~1,600 instructions before Carson's cap held FM's index) - which is why wt_voice.c budgets it (osc_cost). */
#define OSC_LITE 1
int osc_render(struct osc_voice *v, float *l, float *r, int n, float cycles, int mode);

/* The instructions a sample osc_render(mode) costs this voice at `cycles`, estimated from its settings (an upper
   bound of what test_oscvoice.py measures under Unicorn): the CPU guard's currency. */
uint32_t osc_cost(const struct osc_voice *v, float cycles, int mode);

/* One cycle of the note's shape for a picture of it (the pad's shape view): pts[0..n-1] across one note cycle, the
   centre oscillator as drawn before band-limiting, -1..1 (Shape, Width, Sync at its ratio, FM at its amount and ratio;
   Sub, Detune and the Decay are not in one cycle's shape; Noise draws a fixed noise). Returns n, or 0 for n < 2. */
int osc_shape_cycle(const struct osc_params *p, float *pts, int n);

/* The same cycle for a screen (padshape.c): pts[0..n-1] = osc_shape_cycle's points (computed by the very same code) x
   32767, rounded half away from 0 and clamped to -32767..32767; no array of floats on the way. Returns n (any n >= 1:
   one point is the cycle's start), or 0 for n < 1. */
int osc_shape_points(const struct osc_params *p, int16_t *pts, int n);

/* The rows' list names (bank 2, as wt_wave_names; the Decay row's are wt_decay_names, Hold included): "--" + the 5
   shapes; the FM ratios; the Sync steps. */
extern const char *const osc_shape_names[OSC_SHAPES + 1];
extern const char *const osc_fm_ratio_names[OSC_FM_RATIOS];
extern const char *const osc_sync_names[OSC_SYNC_STEPS];

#endif
