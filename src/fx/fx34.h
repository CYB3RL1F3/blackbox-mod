/*
 * FX3 (crusher) and FX4 (flanger): what crusher.c, flanger.c (the DSP, firmware-free: the Mac builds them for the tests)
 * and fx34.c (the glue, flash bank 2) share. Original 1010music Blackbox, firmware 3.1.9.
 *
 * Knob values arrive as the settings store holds them (the ids and ranges are fx34.c's registration):
 *   crusher  bits 1..16 (16 = no quantiser), crush 0..1000 (0 = no rate reduction), drive 0..1000 (0 = none),
 *            gain -24000..12000 milli-dB
 *   flanger  rate step 0..FL_RATES-1 (0.02 .. 10 Hz, log), depth 0..1000, feedback -950..950 (per mille),
 *            delay step 0..FL_DELAYS-1 (0.1 .. 15 ms, log)
 */
#ifndef FX34_H
#define FX34_H
#include <stdint.h>

#define FX34_MAXN  256               /* the longest block processed (the engine's are 128 frames) */
/* 2.5: the two effects' buses (L and R each, 4 KB) in DTCM, the core's zero-wait RAM, below eqx.h's block: taken from
   the top of stock's DTCM pool, whose end patches/master.py lowers to FX34_POOL_END (it holds 0xea30 after boot) */
#define FX34_BUS      0x2001C800u
#define FX34_BUS_BYTES (2u * 2u * FX34_MAXN * 4u)
#define FX34_POOL_END 0x1C800u
#define FL_LINE    1024              /* the flanger's delay line, per channel (a power of two): the longest delay is 15 ms =
                                        720 samples (+ 2 for the interpolation); 2,048 would only cost 8 KB of SDRAM more */
#define FL_RATES   70                /* rate steps: 0.02 * 500^(i / 69) Hz; step 30 = 0.30 Hz */
#define FL_DELAYS  54                /* delay steps: 0.1 * 150^(i / 53) ms; step 36 = 3.0 ms */

struct crush_knobs {
    int32_t bits, crush, drive, gain;
};

struct crush_state {
    float phase, held[2];            /* the sample and hold: carries over from block to block */
    float step, drive_g, drive_mix, gain;   /* where the last block ended (the ramps start there) */
    uint32_t primed;                 /* 0: the next block starts its ramps at its own targets */
};

struct flange_knobs {
    int32_t rate, depth, fb, delay;
};

struct flange_state {
    uint32_t w;                      /* write position */
    uint32_t phase;                  /* the LFO: one cycle = 2^32 */
    float base, depth, fb;           /* where the last block ended (delay in samples, depth 0..1, feedback) */
    float loop[2];                   /* the last sample read per channel (the feedback path) */
    uint32_t primed;
    float line[2][FL_LINE];
};

/* One block in place: the effect's wet only. l and r are n samples each (n <= FX34_MAXN); both are written. */
void crusher_run(struct crush_state *s, const struct crush_knobs *k, float *l, float *r, int n);
void flanger_run(struct flange_state *s, const struct flange_knobs *k, float *l, float *r, int n);
/* From silence: the state as at boot (the flanger's line cleared) */
void crusher_reset(struct crush_state *s);
void flanger_reset(struct flange_state *s);

/* The eight knobs as MIDI targets, X(id, lo, hi): a cell's mod slot (CC, its 0..1 copy, as the Delay's and the Reverb's
   sums read it) moves the knob the effect plays (fx34.c) to clamp(setting + (hi - lo) x sum(amount / 1000 x CC),
   lo, hi), rounded (half away from 0); on the 0..1000 knobs that is the Delay's / Reverb's sum exactly. For ccvis.c's
   FX cell table: X(id, lo, hi) -> {id, 0, SUM_WHOLE, (hi) - (lo), lo, hi}. */
#define FX34_MOD_TARGETS(X) \
    X(0x166, 1, 16) X(0x167, 0, 1000) X(0x168, 0, 1000) X(0x169, -24000, 12000) \
    X(0x16a, 0, FL_RATES - 1) X(0x16b, 0, 1000) X(0x16c, -950, 950) X(0x16d, 0, FL_DELAYS - 1)

/* .. and what the effect plays: k, the four settings of FX 3 (e 0) or FX 4 (store st), with every slot that moves them (fx34.c) */
void fx34_heard(const uint8_t *st, int e, int32_t *k);

/* the knob lists' names (flanger.c) */
extern const char *const fl_rate_names[FL_RATES];
extern const char *const fl_delay_names[FL_DELAYS];

#endif
