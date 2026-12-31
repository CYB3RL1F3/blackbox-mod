/*
 * SCRIPT's engine (2.13), inside: what scr_eng.c, scr_sound.c and scr_curve.c share. The other parts include scr.h
 * alone. Flash bank 2: it calls bank 2 only.
 *
 * WHEN A SCRIPT RUNS. The reader has said what a script reaches (script.h SC_U_*), so each is run the cheapest way that
 * gives its curve:
 *   light    the clock alone, 40 steps at most: called in every block
 *   curved   the clock alone, heavier: made ahead by the disk task, the audio task reads between two points
 *   live     it hears the pad, keeps a value from call to call, or is of level 2: called in every block, once a pad if
 *            it hears the pad, else once
 * What no script reads is not worked out.
 *
 * WHO WRITES WHAT. followers, in_use: any task, a slot more (atomic); the GUI, all of them (scr_slots). The curves: the
 * disk task. `stopped`: both. The rest: the audio task, which no other task interrupts: a program or an instance that
 * it has asked for stays there for the length of the block.
 */
#ifndef SCR_ENG_H
#define SCR_ENG_H
#include <stdint.h>
#include "insert/insert.h"
#include "scripts/scr.h"

#define SCR_INLINE static inline __attribute__((always_inline))

#define BLOCK_FRAMES 128
#define FRAMES_A_SECOND 48000.0
#define PADS 16u
#define PLACES (PADS + 1u)                 /* where a value is read: a pad, or SCR_ALL */

/* a curve made ahead: its points are numbered from beat 0 */
#define POINTS_A_BEAT 96
#define RING_POINTS (8 * POINTS_A_BEAT)    /* 8 beats, from where it plays */
#define HEAD_POINTS (4 * POINTS_A_BEAT)    /* the first 4 beats, kept for Play */
#define RING_AT (HEAD_POINTS + 1)          /* the head has its end point too; the ring follows it */

/* what a pad has to give, a byte a pad: script.h's SC_U_AUDIO bits, and which sets of points */
#define WANT_8 1u
#define WANT_16 2u
#define WANT_32 4u
_Static_assert(!(SC_U_AUDIO & (WANT_8 | WANT_16 | WANT_32)), "want");

struct pad_sound {                         /* a pad's last block, left and right halved together */
    double level;
    double peak;
    double points_8[8];
    double points_16[16];
    double points_32[32];
    double samples[BLOCK_FRAMES];
    float energy;
    uint32_t unused;                       /* (doubles start on a whole 8) */
};

struct curve {
    float *points;                         /* the head, then the ring */
    uint32_t uses;                         /* what its script reads (script.h SC_U_*) */
    volatile int32_t first, end;           /* the ring's good points: first .. end - 1 */
    int32_t from;                          /* the first one that is needed now */
    int32_t next;                          /* the one made next: end, or before it while they are made again in place */
    volatile uint32_t generation;          /* what the ring was made for (curve_generation) */
    uint32_t ring_tempo;                   /* the tempo changes that were counted then */
    float head_bpm;                        /* the tempo that the head was made for */
    uint32_t head_play;                    /* Math.random(): the Play that has heard the head */
    volatile uint16_t head_end;            /* the head's good points: 0 .. head_end - 1 */
    uint16_t head_next;
    float last_good;
    uint32_t bad_points;                   /* since that one */
};

struct moment {                            /* a place in the clock, as a script is given it */
    double beats, seconds, tempo, block_beats;
    uint32_t playing;
    uint32_t unused;
};

/* An instance that is called in every block: all that its call needs, in a line or two of the data cache */
struct script_call {
    const struct sc_prog *program;
    struct sc_inst *instance;              /* 0: it is not there yet */
    float *value;                          /* script_engine.value[script], .. */
    uint32_t readers;                      /* .. and the places in it that get this one */
    uint16_t uses;                         /* what its script reads (script.h SC_U_*) */
    uint16_t steps;                        /* what the next call will take, by the last ones */
    uint16_t bad_blocks : 9;               /* since the last good value */
    uint16_t waited : 7;                   /* .. and that its turn has not come, since its last call */
    uint8_t script, place;
};

struct insert_bank;                        /* scr_sound.c */

struct script_engine {
    /* what every block looks at, side by side for the data cache */
    volatile uint32_t in_use;              /* bit n: somebody follows script n */
    volatile uint32_t stopped;             /* bit n: it has gone wrong, until scr_begins */
    volatile uint32_t lists_due;           /* a script or a slot more or less */
    uint32_t awaited;                      /* bit n: it is in use, and its program is not there yet */
    volatile uint32_t curved;              /* bit n: it is made ahead */
    uint16_t calls;                        /* the light scripts' first, .. */
    uint16_t light_calls;                  /* .. this many */
    uint16_t first_call;                   /* whose turn is first among the others in the next block */
    uint16_t heard_pads;                   /* a script hears them */
    uint16_t marked_pads;                  /* they have SCR_FADE on */
    uint16_t sounded_pads;                 /* they have sounded since the last tick */
    uint8_t clock_read;                    /* some script reads the clock */
    uint8_t from_start;                    /* it plays since beat 0 */
    struct insert_bank *bank;              /* the inserts' own block, once a pad has been heard */
    struct script_call call[SCR_MAX * PLACES];
    /* the clock of the coming block */
    struct moment now;
    float bpm;
    volatile uint32_t clock_moves;         /* how often it has moved: scr_curve.c reads it whole by this */
    volatile uint32_t plays, turns, tempos;            /* how often: Play; Play or Stop; another tempo */
    /* where the clock is in the curves */
    volatile int32_t point;
    float past_point;                      /* 0 .. 1, to the next one */
    uint16_t slot, next_slot;              /* the ring's places of the two */
    struct curve curve[SCR_MAX];
    /* what the settings read */
    float value[SCR_MAX][PLACES];
    volatile uint32_t followers[SCR_MAX];  /* bit q: a slot of pad q follows it; bit SCR_ALL: an FX, a macro */
    uint32_t listed[SCR_MAX];              /* .. when the calls were listed */
    uint8_t want[PADS];
    struct pad_sound sound[PADS];
    struct pad_sound no_sound;             /* a pad's that is quiet: all 0 */
};
_Static_assert(sizeof(struct script_engine) <= SCR_ENG_BYTES, "scr.h gives the engine SCR_ENG_BYTES");
_Static_assert(!(__builtin_offsetof(struct script_engine, sound) & 7u) && !(sizeof(struct pad_sound) & 7u), "doubles");
_Static_assert(!(__builtin_offsetof(struct script_engine, now) & 7u), "doubles");
_Static_assert((RING_AT + RING_POINTS) * 4 <= SCR_CURVE_BYTES, "scr.h gives a curve SCR_CURVE_BYTES");

uint8_t *j3_block_b2(void);
uint8_t *master_block_b2(void);

SCR_INLINE struct script_engine *scr_engine(const uint8_t *j)
{
    return j ? (struct script_engine *)(void *)scr_block(j) : 0;
}

SCR_INLINE const struct scr_ready *scr_ready_of(const struct script_engine *e)
{
    return (const struct scr_ready *)(const void *)((const uint8_t *)e + SCR_ENG_BYTES);
}

/* the values are kept within this: past every setting's end even at an Amount of 0.1 % */
#define VALUE_TOP 1.0e6f
SCR_INLINE float scr_within(float value)
{
    if (value > VALUE_TOP)
        return VALUE_TOP;
    return value < -VALUE_TOP ? -VALUE_TOP : value;
}

SCR_INLINE int scr_is_number(float value)
{
    union {
        float f;
        uint32_t bits;
    } x = {value};
    return x.bits << 1 < 0xff000000u;
}

SCR_INLINE void scr_tell_clock(struct sc_inst *in, unsigned uses, const struct moment *now)
{
    if (uses & SC_U_BEATS) {
        in->v[SC_BEATS] = now->beats;
        in->v[SC_BARS] = now->beats * 0.25;
        in->v[SC_STEPS] = now->beats * 4.0;
    }
    if (uses & SC_U_TEMPO) {
        in->v[SC_TEMPO] = now->tempo;
        in->v[SC_BLOCK] = now->block_beats;
        in->v[SC_SECONDS] = now->seconds;
    }
    if (uses & SC_U_PLAYING)
        in->v[SC_PLAYING] = now->playing ? 1.0 : 0.0;
}

/* scr_eng.c. Audio or disk task: script n has gone wrong. No other call, its settings go back to their knobs */
void scr_stop(struct script_engine *e, unsigned n, const struct sc_inst *in, int result);

/* scr_sound.c, audio task. In every block: the pads that scripts hear have their marks */
void scr_mark_pads(struct script_engine *e);
/* .. When the lists have changed: those that no script hears any more lose them */
void scr_forget_pads(struct script_engine *e);

/* scr_curve.c, audio task: the values of the curved scripts in this block. Disk task: curve n is of another program */
void scr_read_curves(struct script_engine *e, const struct scr_ready *ready);
void scr_new_curve(struct curve *c, const struct sc_prog *p, float *points);
#endif
