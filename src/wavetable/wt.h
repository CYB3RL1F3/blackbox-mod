/*
 * The Wavetable pad mode's engine (wt_dsp.c, flash bank 2; also built for the Mac by host/build.sh).
 *
 * 20 tables. A table is WT_FRAMES frames; a frame is one cycle drawn from a harmonic spectrum, stored at WT_LEVELS
 * band limits (512 harmonics down to 2), each level at its own length, int16. A note reads the level whose top harmonic
 * stays under the Nyquist frequency for its pitch, so nothing folds back however high it plays, and morphs between two
 * neighbouring frames by Position. Its Decay is the note's length: the level follows a quarter cosine over it (-3 dB
 * half way, silence at the end, where the note ends and frees its voice), and Sweep moves the position across that same
 * time. The list's last step, Hold (shared with the Oscillator mode, osc.h), holds the level with no end of its own: the
 * pad's envelope ends it (Gate / Toggle), or wt_voice.c after 60 s (Trigger); Sweep then travels across those 60 s.
 * Detune adds two more oscillators either side for a wide pad; Unison 5 / 7 (the pad's "Unison:" row) four or six.
 */
#ifndef WT_H
#define WT_H
#include <stdint.h>

#define WT_TABLES     20
#define WT_FRAMES     8
#define WT_LEVELS     9
#define WT_HMAX       512                           /* the most harmonics a frame has (level 0) */
#define WT_FRAME_LEN  10176                         /* int16 a frame: 4 x 2048 + 1024 + 512 + 256 + 128 + 64 */
#define WT_TABLE_LEN  (WT_FRAMES * WT_FRAME_LEN)
#define WT_TABLE_BYTES (WT_TABLE_LEN * 2)           /* 162,816 */
#define WT_WORK_FLOATS (2 * 2048 + 2 * (WT_HMAX + 1))
#define WT_SR         48000
#define WT_DECAY_STEPS 24                           /* the Decay list: 0.1 s .. 60 s in musical steps, */
#define WT_HOLD        WT_DECAY_STEPS               /* ... then Hold (the row's 25th name) */
#define WT_DUR_HOLD    0xffffffffu                  /* struct wt_voice dur of a Hold note */

struct wt_voice {
    uint32_t phase[3];        /* centre, below, above */
    uint32_t t, dur;          /* samples since the note began (Hold: stops at 2^31 - 1); its length (the Decay) */
    float pos, dpos;          /* frame position 0 .. WT_FRAMES - 1 and its step a sample (Sweep) */
    uint32_t inner[4];        /* Unison 5 / 7: the inner sides' phases, below (2) then above (2) */
    uint8_t oscs;             /* the oscillators a note with Detune plays: 5 or 7; anything else (0: a zeroed voice)
                                 3, the sound before the row (the caller's: wt_note_on leaves it) */
    uint8_t lv[3];            /* the caller's (wt_voice.c: the note's live rows), in what was padding: nothing here
                                 reads or writes them */
};

/* Draw table `table` (0 .. WT_TABLES - 1) into dst (WT_TABLE_LEN int16). work: WT_WORK_FLOATS floats of scratch.
   Not for the audio thread. wt_generate_frame draws one of its WT_FRAMES frames (dst = the table's base). */
void wt_generate(int table, int16_t *dst, float *work);
void wt_generate_frame(int table, int frame, int16_t *dst, float *work);

/* The cache of drawn tables. A slot's table lives in a block of WT_TABLE_LEN int16 that the CALLER gives it, base[s]:
   on the unit, from the firmware's SDRAM heap from when a pad first plays a table until the next file command that uses
   the heap (wt_voice.c), so the cache itself is a few dozen bytes of permanent memory. */
#define WT_SLOTS 8
struct wt_cache {
    uint32_t magic, clock;
    int8_t table[WT_SLOTS];      /* the table a slot holds, -1 = none */
    uint8_t frames[WT_SLOTS];    /* its frames drawn so far: WT_FRAMES = ready for the audio task */
    uint32_t used[WT_SLOTS];     /* the clock when a pad last wanted it */
    int16_t *base[WT_SLOTS];     /* the slot's block (0 = it has none) */
};
/* GUI task, once a frame: `want` = a bit for each table a pad uses now. Draws a part of one frame at most (~1 M
   instructions: a table takes ~50 steps), into a block a slot already has; the part drawn so far is kept in the
   scratch. Returns what it did, or what it needs from the caller first: */
#define WT_STEP_IDLE  0          /* nothing to draw */
#define WT_STEP_DREW  1          /* drew a part of a frame (the frame's count goes up when its last part is drawn) */
#define WT_STEP_WORK  2          /* a frame to draw, and work is 0: scratch first (WT_WORK_FLOATS floats; the caller
                                    sets a new one's first word to 0: nothing half drawn in it) */
#define WT_STEP_BLOCK 3          /* + s: a wanted table has no slot, and slot s, which has no block, is to hold it */
int wt_cache_step(struct wt_cache *c, float *work, uint32_t want);
/* Audio task: table `table`'s data if it is drawn whole, else 0 (that note is silent until it is). */
const int16_t *wt_cache_get(const struct wt_cache *c, int table);

/* Milliseconds a Decay list step stands for (0.1 s at 0, 60 s at WT_DECAY_STEPS - 1; any later step - Hold, a corrupt
   value - reads 60 s). */
uint32_t wt_decay_ms(unsigned step);

/* The rows' list names (bank 2: registered only with bank 2 present, src/chop/chopmode_b2.c): "--" + the 20 tables, the
   steps and Hold */
extern const char *const wt_wave_names[WT_TABLES + 1];
extern const char *const wt_decay_names[WT_DECAY_STEPS + 1];
/* bank 2 (wt_voice.c), for chopmode_b2.c sel(): setting `id` of a Sample pad's store (P_MODE 0), else 0 - the same
   answer as two of stock's searches (FUN_08093e9c), P_OSC / P_WT from wt_voice.c's kept places, P_MODE only when it
   counts */
int wt_pad_sel(const void *store, int id);

/* Start a note: position 0..1000 (per mille of the table), sweep -1000..1000 (of the table, across the note's length;
   60 s for Hold) - the units the rows store. Decay WT_HOLD: Hold; any step past it is 60 s. */
void wt_note_on(struct wt_voice *v, unsigned decay_step, int position_pm, int sweep_pm);

/* Add n samples of the note into out_l (and out_r, or 0 for mono) at `cycles` cycles a sample (frequency / 48000),
   detune 0..50 cents (with it v->oscs oscillators: 3 unless 5 / 7). Returns how many samples it produced: fewer than n
   means the note has ended (never for Hold). A table of 0 (still being drawn) gives silence, the note's time still
   running. */
int wt_render(struct wt_voice *v, const int16_t *table, float *out_l, float *out_r, int n, float cycles,
              unsigned detune_cents);
/* wt_render into l and r that it WRITES instead of adding to: [0, its answer) bit for bit what wt_render adds into a
   zeroed buffer; in stereo (out_r not 0, the unit's) nothing written past the note's end or while the table is still
   being drawn (table 0); mono writes all n */
int wt_render_set(struct wt_voice *v, const int16_t *table, float *out_l, float *out_r, int n, float cycles,
                  unsigned detune_cents);
/* wt_render (it ADDS) with the note's level ramped across the n samples: in 0 from where it is to 0, in 1 from 0 to
   where it ends - two of them into one zeroed buffer, the note as it was and as it is now from the same phases, are a
   one-block crossfade (wt_voice.c: a sounding note's live change). Mono (out_r 0): wt_render. */
int wt_render_xf(struct wt_voice *v, const int16_t *table, float *out_l, float *out_r, int n, float cycles,
                 unsigned detune_cents, int in);
/* 2.7: a Wavetable note's start (wt_voice.c, the audio task): the levels kept by wt_render_set (wt_dsp.c THE LEVELS
   KEPT) found from here on at `memo` (the J3 block's J3_WTMEMO; its entries stay) */
void wt_levels_start(void *memo);
/* 2.7 FR1 (wt_dsp.c, the unit's build only): Sweep 0 frame pairs read from copies in DTCM. wt_fr1_touch: table memory
   (a heap block of the cache, or wt_voice.c's D2 copy) is about to be written (GUI / disk task): the copies made before
   are not read again. wt_fr1_boot: the app being built (main, before the scheduler): their RAM zeroed, once a boot */
void wt_fr1_touch(void);
void wt_fr1_boot(void);
/* ... wt_fr1_step: the disk task, once an audio block (wt_voice.c live_scan): the copy the audio task asked for */
void wt_fr1_step(void);

#endif
