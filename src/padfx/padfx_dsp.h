/* A pad's own filter and delay (2.9): the sound. padfx_dsp.c (flash bank 2, audio task): what it does; padfx.c has the
   settings, pdmem.c the delays' memory. insert_dsp.c and insedit.c read the marks below. */
#ifndef PADFX_DSP_H
#define PADFX_DSP_H
#include <stdint.h>

enum { PFX_LP, PFX_BP, PFX_HP, PFX_NOTCH };  /* the Mode list's order */

struct pfx_state {
    float s[4], z[4], p[4];                  /* the filters, L s1 s2, R s1 s2: on what is heard of the line; on the whole
                                                sound; Ping-Pong: on the left that goes back in */
    float k[6], k_to[6];                     /* their coefficients (pfx_coef) where the last block ended, and where they go */
    float mix[3], mix0[3];                   /* hp, bp, lp at the block's end; where a change of mode left from */
    float cut_for, res_for, comp;            /* the last knobs worked out; the loop gain's part for the peak */
    float gs, gf, go;                        /* the send's, the loop's and the output's gain, where the last block ended */
    float send_for, send_to;                 /* the last Send worked out, its gain */
    uint32_t gap, gap2, d;                   /* the read points, 1/128 frames behind the write point (gap2: the right's and
                                                the feedback's, twice as far with Ping-Pong); where gap glides to */
    float bpm_for;                           /* what d was worked out from: Sync and the tempo, or SYNC_FREE and Time */
    uint32_t sync_for;
    uint32_t stamp;                          /* the audio block it last ran in */
    uint8_t f, a, mode, moves;               /* what ran: the loop's filter, the whole sound's; the mode; k is not k_to yet */
    uint8_t wide, pp, fresh, mstep;          /* two channels (else what is held is the same on both); Ping-Pong; a clean
                                                start; blocks of a mode change left */
    uint8_t live, drop, how, turn;           /* it still rings; its repeats must go: the next block fades them out; the delay's
                                                last Mode but Off (+ what values() keeps while the Mode's knob turns); GUI: blocks
                                                left until that knob rests (page2.c turning; the audio task counts them down) */
};
struct pfx_bank {                            /* the end of struct pf (padfx.h): zero until the first of these settings */
    struct pd_pool *pool;                    /* the delays' memory (pdmem.c), 0 until the first sound sent into one */
    const uint8_t *engine;                   /* seqsrc_tick's */
    float bpm;                               /* the tempo this block */
    uint32_t have;                           /* a bit per pad whose marks are on */
    uint32_t ran, was;                       /* pads whose stage has run since the last tick; before that one */
    struct pfx_state st[16];
};

/* The marks, in insert.h's set / state bytes: bank 1's insert_tick leaves all three alone */
#define PFX_FADE  2u                         /* ins_state.fade: the pad has a filter / delay (bit 0 stays insedit.c's) */
#define PFX_TYPE  0x80u                      /* ins_state.type, and */
#define PFX_AT    0x80000000u                /* ins_bank.in_at, turned over: the same. ins_render and ins_input compare these two
                                                in every block: such a pad fails there, so the others are not asked anything new */
#define PFX_MODEL 0x40u                      /* ins_set.model of a pad with no insert: render it in its own buffer */
#define PFX_LIVE  0xC0u                      /* ins_set.input with no source: render it with no voice sounding */

struct ins_set;
struct pf;
void pfx_tick(const uint8_t *engine, struct pf *f);   /* once a block, before the pads render (seqsrc.c) */
void pfx_run(const struct ins_set *set, float *l, float *r, int n);   /* the pad's mix, after its insert (insert_dsp.c) */
int pfx_ran(const struct ins_set *set);      /* it has, this block */
int pfx_two(const struct ins_set *set);      /* it had, the block before, and gave two channels */
void pfx_look(const uint8_t *m, unsigned q);  /* pad q's insert settings were written again (insedit.c): its marks are looked at in the next tick */
#endif
