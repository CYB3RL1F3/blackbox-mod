/*
 * Clip time-stretch models: what stretch.c (firmware glue, bank 1) and stretch_dsp.c (the DSP, bank 2; also built
 * for the Mac) share.
 *
 * Stock's clip stretch is beat slicing (NOTES, TIME STRETCH): each slice of the clip starts on the tempo grid at its
 * own source position and plays at the pad's pitch until the next one takes over. A model changes only what happens
 * INSIDE one slice: the slice's source span is laid over its span on the grid, so it ends where the next slice starts
 * in the source as well as in time. Every slice still starts where stock starts it, so sync is stock's.
 *
 * One struct str_seg per live stock segment. Fresh (magic != STR_MAGIC or a new slice start) = reset.
 */
#ifndef STRETCH_H
#define STRETCH_H
#include <stdint.h>
#include "stretch/tempo.h"
#include "chop/chop.h"
#include "clips/slip.h"
#include "clips/clipspd.h"

enum { STR_STOCK, STR_SMOOTH, STR_KEYFRAME, STR_CYCLIC, STR_TEXTURE, STR_MODELS };

#define STR_MAGIC 0x53545233u    /* "STR3": bump with the layout (STR3: + cs, the join's side match) */
#define STR_KF_RING 512          /* keyframes kept per set (power of two) */
#define STR_SCRATCH 4096         /* the fetch area: L in the first half, R in the second */
#define STR_SM_REACH 640        /* Smooth's search, frames each way: more than half a 41 Hz cycle (tester bass clicks 10-25) */
#define STR_SCRATCH_ALL (STR_SCRATCH + 512 + 2 * STR_SM_REACH + 512)   /* floats the caller passes: + Smooth's two
                                                                         search windows */

/* Where the source comes from. Firmware: stock's sample object and its fetch; Mac: two arrays. */
struct str_src {
    void *obj;
    int32_t lo, len;                                 /* frames: the part that sounds (a clip's selection) */
    int stereo;
    /* n frames from pos into l / r (r may be 0 for mono); anything outside lo..len-1 reads as 0 */
    void (*fetch)(const struct str_src *s, float *l, float *r, int n, int32_t pos);
    uint64_t *prof;                                  /* firmware: str_bank.prof (cycles in the fetch, frames); host: 0 */
    int32_t ms, me;                                  /* Reversed (stretch_dsp.c fetch_rev): the slice the source is
                                                        mirrored in; 0 / 0 otherwise */
    int32_t ws, we, q0;                              /* a Clip's Reverse (fetch_slip): ms its centre, me the file's
                                                        length, ws .. we - 1 the clip in it, q0: slip.h */
};

struct str_grain {                                   /* a read head: position = i + f */
    int32_t i;
    float f;
};

struct str_kfset {                                   /* keyframes in a ring: absolute position (24.8) and value */
    uint32_t pos[STR_KF_RING];
    float val[STR_KF_RING];
};

struct str_kfrd {                                    /* reading one set: window = keyframes m, m + 1 */
    uint32_t m;
    float u, len, inv, v0, dv;
};

struct str_kfph {                                    /* a keyframe playhead */
    int32_t i;
    float f;
    struct str_kfrd l, r;
};

struct str_seg {
    uint32_t magic;
    int32_t start;                                   /* the slice's first source frame */
    float span;                                      /* its length in the source */
    uint32_t t;                                      /* output frames since the slice started */
    uint8_t model, stereo, splicing, fresh;
    /* grain engine (Smooth, Cyclic) */
    struct str_grain cur, old;
    int32_t age;                                     /* output frames since cur started */
    float cs;                                        /* Smooth: how well the join's side matched (0..1): the fade keeps
                                                        the power of what did not */
    /* keyframe engine */
    struct {
        uint32_t m_l, m_r;                           /* keyframes written so far, per set */
        int32_t an;                                  /* next source frame to analyse */
        float vprev[2], dprev[2];
        int sprev[2];
        int32_t last_n[2];
        uint32_t last[2];
        struct str_kfph ph[2];
        struct str_kfrd ref;
        int32_t ref_i;
        float ref_f, w, winc;
        uint8_t cur;
    } kf;
    struct str_kfset set[2];                         /* L, R (mono: only L) */
};

/* The firmware's SDRAM area (master.c: STR_OFFSET in its block): a slot per live model segment. */
#define STR_PTR_OFFSET (0x56800u + 0x3e100u)   /* in master.c's block: the area's address */
#define STR_SLOTS 32
#define STR_STALE 256            /* reads (of any clip segment) without a visit before a slot is free again */
#define STR_BANK_MAGIC 0x53544241u   /* "STBA": cj = the attack scan, sn gone; STB9: + sn, cr.placing; STB8: + prof */
struct str_own {
    const uint8_t *seg;          /* the stock segment it follows */
    uint32_t seq;                /* the read it was last visited on */
    int32_t next, start, slice;  /* where stock will read next; the slice's first frame and index */
    uint8_t stock, model, spare[2];   /* stock: 1 = joined mid-way, or the model changed: stock plays the rest */
};
struct str_clipinfo {            /* clipsel.c: what the Waveform screen's knobs need about a pad's clip */
    uint8_t *eng;                /* the pad's engine object (setup writes it; tempo detection reads its sample) */
    uint32_t frate;              /* the file's rate (setup writes it) */
    int32_t s, e, beats;         /* the selection as the knobs last set it (e 0 = file end; beats 0 = Auto) */
    uint8_t have, fail, spare[2]; /* have: 1 = newer than the screen's store copy; fail: the last detection gave up (1..3) */
};
struct str_audition {             /* clipsel.c: a Clip pad playing while stopped (one block at a time) */
    uint8_t *pad;
    int64_t quant;
    uint8_t sync, on;
    union {
        struct {
            uint16_t slip;       /* a bit a pad: its reads go through slip_read (Reverse On, a slot on it, or still turning).
                                    Here: cleared with the area by bank 1, and one load away from every read */
            uint16_t spd;        /* .. through spd_any (2.12: a Clip with a Speed, a pad on Texture) */
        };
        uint32_t both;           /* the same load */
    };
};
/* A slice spawned on the marker path (Slicer with Sync on, Clip with Sync = Slice), as stock sized it at the spawn
   (FUN_08065290's start / span / slot: research/slicer/SLICER_PLAYBACK_RE.md 1.4). kind 0 = none: the old path. */
enum { MK_NONE, MK_CUT, MK_THRU, MK_CLIP };   /* Slicer PlayThru off (source window = the slice) / on / Clip markers */
struct str_mark {
    int32_t start, span, slot;   /* source frames at the slice's start, its source length, its length on the clock */
    uint8_t kind, folded, spare[2];   /* folded: stock's silent tail was moved into the hold (the model fills it) */
};
/* A Slicer slice's Direction (2.6, stretch_dsp.c dir_latch): latched per pad, per stock segment, at the slice's trigger */
enum { DIR_FWD, DIR_REV, DIR_GLITCH, DIR_RANDOM };
struct str_dir {
    int32_t s, e, l, slice;      /* the slice's start / end (source frames), Glitch's loop length, the slice's index */
    uint8_t dir, fade, spare[2]; /* the Direction this trigger plays (Random already rolled); Glitch's fade, frames */
};
/* Clip Speed (clipspd.inc), a pad's */
struct spd_lay { uint32_t note; int32_t k, a, g; };   /* a layer's note: its newest slice, the ticks its pass and it began at */
struct spd_pad {
    struct spd_lay l[2];
    int32_t T, Tp, lo, len;      /* the plan: the clip's ticks at x1, at its Speed; its source, first frame and length */
    uint16_t n, n0;              /* its slices; stock's */
    uint8_t sp, grid, tape, mine;    /* its Speed; 0 no clock, 1 even slices, 2 markers; Stretch Stock; a bit a segment that follows it */
    uint8_t want, want_m;        /* the app's side (spd_want): Speed and Stretch, one store */
    uint8_t ms;                  /* .. Grain Size */
    uint8_t again : 1, set : 1, have : 1;    /* look again next block; stock has set the pad up; the plan is there */
    int32_t nT, told;            /* stock's own ticks (its last setup's); the length the app knows */
};
struct spd_bank {
    uint32_t magic;              /* SPD_MAGIC: the rest is set up */
    uint16_t wants, regrid;      /* a bit a pad (the app's side); the clock moved in this block */
    int32_t tick, jump;          /* the clock at the last block; how far it jumped in this one */
    struct spd_pad p[16];
    uint16_t scat[16];           /* Texture's Scatter (the app's side) */
    float tempo;
};
#define SPD_MAGIC 0x53504431u
#define SLIP_MAGIC 0x534c4931u
#define DIR_MAGIC 0x44495231u    /* "DIR1": dl and rng set up (bank 2; bank 1's clear stops at the scratch) */
struct str_bank {
    uint32_t magic, seq, scan;
    uint8_t model[16];           /* each pad's Stretch, as stretch_tick last read it */
    struct str_clipinfo clip[16];
    struct str_audition aud;
    float tempo;                 /* clipsel.c: the engine clock's tempo, last Clip block */
    struct str_own own[STR_SLOTS];
    float scratch[STR_SCRATCH_ALL];
    struct str_seg st[STR_SLOTS];
    struct tempo_job tj;         /* clipsel.c: one tempo detection at a time, a step per block */
    struct str_mark mk[16][4];   /* stretch.c mk_spawn: per pad, per stock segment, a marker slice (Slicer / Sync = Slice) */
    struct chop_job cj;          /* chop.c: one file's attack scan at a time (every ChopShop chop lands on its hits) */
    struct chop_run cr;          /* chop.c: the chop operation in flight */
    /* every build (bank 2 is the same for P and normal): DWT cycles in the models, read over USB. [0] cycles in the
       source fetch, [1] frames fetched (per channel pair), [2] cycles in str_clip in all, [3] output frames rendered */
    uint64_t prof[4];
    /* bank 2 only (stretch_dsp.c), behind everything bank 1 reads: the slice Directions' latches */
    uint32_t dmagic;             /* DIR_MAGIC = rng and dl are set up */
    uint32_t rng;                /* Random's own xorshift32 (stock's rand() is never called) */
    struct str_dir dl[16][4];    /* per pad, per stock segment */
    uint8_t dhot[16];            /* per pad: bit i = dl[pad][i] plays a Direction (not Forward); 0 = every read of
                                    the pad is stock's but a new note's first */
    uint32_t slmagic, slp;       /* SLIP_MAGIC: aud.slip and slp are set up; slp: struct slip_bank (revmod.h struct rv) */
    struct spd_bank sp;          /* Clip Speed */
};
/* A stock segment's byte the spawn clears (patches/filter.py: FUN_08065290's and FUN_08065550's spawn store the +0x3c
   flag as a word, so +0x3d .. +0x3f, which stock never reads or writes, are 0 at every spawn). stretch_dsp.c sets it at
   the note's first read: 0 = this read is the note's first (the trigger, when it sits on the slice's start) */
#define SEG_MARK 0x3f
#define SEG_OURS 0x3d            /* .. 1: this one follows Clip Speed's plan (clipspd.inc); 2: let go by it, as it was */

/* bank 2: one clip segment read through a model; -1 = stock reads it */
int str_clip(uint8_t *mem, uint8_t *pad, int model, float rate, int32_t pos, int n, int *used, float *frac, void *out,
             void **result);
/* bank 2, through stretch_thunk.S (rn_hook) with bank 2 live: filter.c read_any's first question, every clip read.
   The pad's Stretch model (str_clip), or a Slicer slice's Direction; -1 = stock reads it */
int str_read_b2(float rate, uint8_t *pad, int32_t pos, int n, int *used, float *frac, void *out, void **result);

/*
 * Render n output frames of a segment. start = the slice's first source frame (a change resets the state), span =
 * its length in the source;
 * rate = the pad's pitch (source frames per output frame, stock's); ref_rate = the slice's source length / its length
 * on the grid (source frames per output frame the slice must cover). out_r may be 0 for a mono source.
 * Returns the source position the play head is at (for the caller's bookkeeping).
 */
int32_t str_render(struct str_seg *g, int model, const struct str_src *src, int32_t start, float span, float rate,
                   float ref_rate, float *out_l, float *out_r, int n, float *scratch);

/* Texture's state, in the place of the keyframe engine's (one model at a time, a change starts afresh). cur and old share cur.f */
struct __attribute__((may_alias)) tx_state {
    uint32_t rng;                /* xorshift32: runs on from slice to slice */
    int32_t hop;                 /* half a grain, output frames */
    float ga, gb;                /* the gains reached: cur's, old's */
    float xy, xx, yy;            /* what the two have in common, since the grain began */
    uint16_t ms, scat;           /* the knobs, as the newest grain was born with them */
    const uint8_t *pad, *seg;    /* whose they are: asked at a grain's birth (clipspd.inc tx_ask) */
    const struct spd_bank *sp;
};
_Static_assert(sizeof(struct tx_state) <= sizeof(((struct str_seg *)0)->kf), "Texture's state fits the keyframe engine's");
#define TX(g) ((struct tx_state *)(void *)&(g)->kf)
/* str_render for Texture (TX(g)'s pad, seg, sp first; built for a Mac: its ms, scat) */
int32_t str_tx(struct str_seg *g, const struct str_src *src, int32_t start, float span, float rate, float ref_rate, float *out_l, float *out_r,
               int n, float *scratch);

#endif
