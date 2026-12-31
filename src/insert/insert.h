/* Per-pad insert effects: what insert.c (firmware glue) and insert_dsp.c (the effects; also built for the Mac) share. */
#ifndef INSERT_H
#define INSERT_H
#include <stdint.h>

#include "transient/transient.h"

enum { INS_OFF, INS_PHASER, INS_FLANGER, INS_GATE, INS_TRANS, INS_TYPES };
enum { PH_PEBBLE, PH_NINETY, PH_VIBE, PH_DEEP, PH_STEPS, PH_MODELS };
enum { FL_ELECTRA, FL_JET, FL_TAPE, FL_METAL, FL_MODELS };

#define INS_LINE   1024          /* frames of delay line per channel (21 ms), a power of two */
#define INS_STAGES 12

/*
 * The pad's settings, every knob 0..1. The six are shared by Phaser and Flanger; the Gate has its own five
 * (it listens to the pad's own signal and uses no delay line at all, so it costs no SDRAM - see NOTES.md on the
 * 2026-10-09 dropouts), and borrows Mix from the shared set because that one means the same thing either way.
 */
enum { IN_OFF, IN_LEFT, IN_RIGHT, IN_STEREO, IN_SOURCES };
#define IN_FADING 0x80u          /* 2.6, set[].input: an edit switched Input off while it played (insedit.c); with the
                                    source in the low bits, the pad's next block fades the line out (insert.c add_input) */
#define IN_HELD   0x90u          /* 2.12: ... Off, but the pad keeps the two channels In 1+2 gave it for a while (insedit.c in_two) */

struct ins_set {
    uint8_t type, model, input;              /* model: on an Off pad 0, or 0x80 while an edit's fade-out is due (2.6) */
    uint8_t fx34;                            /* the pad sends to FX3 / FX4: fx34.c (bank 2) writes it once a GUI frame,
                                                insert_on gives the pad a mix buffer of its own for it */
    float rate, depth, manual, fb, spread, mix;
    float thresh, attack, hold, release, floor;
    struct ts_params ts;                     /* Transient (transient.c): its own seven settings */
};

struct ins_state {
    uint8_t type, model, primed;             /* type / model: what this state belongs to (bank 2's ins_render sets them;
                                                insert_tick puts type back to Off for an Off it reads, as before,
                                                unless an edit's fade-out is due) */
    uint8_t fade;                            /* 2.6, insedit.c: a GUI edit changed the type / model; if the pad is
                                                rendered within 2 audio blocks of it (edit_at: it was sounding), that
                                                block fades from what ran to what runs (insert_dsp.c ins_render) */
    uint32_t phase, rng, w;
    float depth, manual, fb, mix;            /* the knobs, smoothed once a block */
    float lamp[2];                           /* Vibe: the bulb's brightness, which lags the oscillator */
    float env, gain;                         /* Gate: the follower, and where the gain has got to */
    float hold_left;                         /* Gate: milliseconds of hold still owed */
    uint8_t open;                            /* Gate: whether it is letting sound through */
    uint8_t late;                            /* 2.12, with INS_ONCE: the insert does run, and what is in the scratch is added
                                                after it (insedit.c in_late) */
    uint16_t edit_at;                        /* insedit.c: AUDIO_BLOCKS (low 16 bits) at that edit */
    float held[2], glide[2];                 /* Steps: this step's value and where the sweep has got to */
    float cur[2][4];                         /* per channel: the all-pass coefficient(s), or the delay in frames */
    float ap[2][INS_STAGES];
    float loop[2];                           /* what feeds back */
    float tone[2];                           /* the wet path's low-pass */
    struct ts_state ts;                      /* Transient: its followers and gain */
    float line[2][INS_LINE];
};

/* One block, in place. r may be 0 (a mono mix). A change of type or model (the Transient's too) starts what runs from a
   clean state; made by an edit while the pad sounds (fade), the block is an S-curve from what ran to it (Off: dry). */
void ins_render(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n);
int ins_input(const struct ins_set *p, void *buf, float **ch, int n);   /* insedit.c (bank 2): 1 = a fade block or In 1+2, done;
                                    ch: the two channels of stock's mix buffer `buf`, the second 0 while it has one (2.12:
                                    In 1+2 gives it both) */
/* 2.12, bits of ins_state.type that ins_input leaves for the ins_render that follows (it finds a type that is not the pad's, so
   a pad without them is not asked anything new): what becomes of the right side the insert gives */
#define INS_NARROW 0x40u         /* it is faded to the left over the block: In 1+2 goes */
#define INS_ONCE   0x20u         /* no insert: the pad's other part has been through it in this block */
#define INS_COPY   0x10u         /* it is the left one */
#define INS_JOIN   0x08u         /* it is faded in from the left */
#define INS_START  (INS_NARROW | INS_JOIN)   /* ... within 36 frames: a clip starts, and its own right side is in there */
#define INS_WIDEN  (INS_START | INS_COPY)    /* ... and there was none until now: its sweep starts where it belongs */
#define INS_XF_FRAMES 512        /* the switch's scratch: 2 x this many floats (insert_dsp.c ins_scratch) */

/* 2.13, scr_eng.c: a script hears this pad. In ins_state.fade, beside padfx_dsp.h's PFX_FADE, with PFX_TYPE in .type as there; the rest
   of its marks (in_at turned over) is for a pad with the second filter or the delay only */
#define SCR_FADE   4u

/* insert.c's bank (master.c's SDRAM block + 0x56800 + 0xb000) starts {magic, scan, set[16]}: pad q's fx34 is here */
#define INS_MAGIC  0x494e5335u   /* "INS5" (2.6: st[].fade / edit_at; "INS4" CYBERBOX: set[].fx34; "INS3" 3.3.u: the
                                    Transient's state): bumped with the layout or a meaning. The SDRAM keeps its
                                    contents through a reset and a reflash, so an old magic would vouch for bytes an
                                    older build wrote by other rules (fx34.c finds the bank by it too) */
#define INS_AUDIO_BLOCKS (*(volatile uint32_t *)0x2400a58cu)   /* stock's audio block count (wt_voice.c AUDIO_BLOCKS) */
#define INS_LIVE_BLOCKS  2u      /* an edit this many blocks old or less: the pad rendering now was sounding at it */
#define INS_FX34_AT(q) (8u + (q) * sizeof(struct ins_set) + __builtin_offsetof(struct ins_set, fx34))
int b2_live(void);               /* cpu.c: is flash bank 2, where ins_render lives, the matching payload */

#endif
