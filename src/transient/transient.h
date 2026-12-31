/* Transient shaper (transient.c): what the insert (insert.h / insert_dsp.c) and the Mac renders share. */
#ifndef TRANSIENT_H
#define TRANSIENT_H
#include <stdint.h>

enum { TS_DIFFER, TS_PUNCH, TS_SMOOTH, TS_MODELS };

struct ts_params {
    uint32_t model;
    float attack, sustain, speed, length, output, mix;   /* -1..1, -1..1, 0..1, 0..1, 0..1 (0.5 = 0 dB), 0..1 */
};

struct ts_state {
    float lp, ef, ea, es, gs, gp;
    int32_t hold;
    uint32_t magic;
    uint32_t model;                      /* the model the envelopes belong to (Smooth's are in power, not amplitude) */
};

#define TS_MAGIC 0x54535431u             /* "TST1": ts_state set up, its followers belong to ts_state.model */
#define TS_PRIME 0x54535450u             /* "TSTP": start primed from the input (transient.c): the insert's switch to the
                                            Transient, made by an edit while the pad sounds (insert_dsp.c) */
#define TS_RESUME 0x54520000u            /* "TR" | the audio block (low 16 bits) of an edit that took Attack / Sustain off
                                            0 / 0 (insedit.c): primed if the pad renders soon after it */

/* One block, in place. r may be 0 (a mono mix). */
void ts_block(struct ts_state *s, const struct ts_params *p, float *restrict l, float *restrict r, int n);

#endif
