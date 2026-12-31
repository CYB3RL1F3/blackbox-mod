/*
 * MOD sequences (step modulation, CYBERBOX): what the sequencer side (seqfix.c in bank 1, stepmod.c in bank 2) shares
 * with the SEQ modulation source, the MOD page and the sends. Every file that uses it includes this one copy.
 *
 * A sequence cell's mode is param 0xb7: 0 PADS, 1 KEYS, 2 MIDI, 3 MOD. A MOD sequence plays no sound: each step holds
 * one value 0..127 (0 = empty), stored as a normal note event (type 1) at step k's start (k x the step's ticks) with
 * the value where a Keys note has its pitch (event + 0x10). Patterns, copy, the grid clipboard, clear, UNDO and save
 * keep them as they keep notes.
 * Sequence n (1..16) is the cell at row (n - 1) / 4, column (n - 1) % 4 (cell id 0x100 | row << 4 | col; the engine's
 * id 0x10000 | row << 8 | col).
 */
#ifndef STEPMOD_H
#define STEPMOD_H
#include <stdint.h>
#include "core/j3.h"

#define STEPMOD_PARAM 0xb7u                     /* the sequence's mode */
#define STEPMOD_MODE 3u                         /* ... MOD */
#define STEPMOD_SEQS 16u
#define STEPMOD_CLASS(mode) (((mode) + 1u) >> 1) /* 0 PADS, 1 KEYS / MIDI, 2 MOD: a switch that changes the class
                                                   clears the notes (stock's backup to UNDO first), as PADS <-> KEYS */
#define STEPMOD_MAX 127u                        /* a step's value: 0 (empty) .. 127 */

/* The modulation source code (16 bits, where a mod slot keeps its source): 0x4000 | glide << 5 | seq.
   seq 0 = None, 1..16 = that sequence; glide 0..20 = 0.00 .. 1.00 s in 0.05 s steps; bits 10-13 spare; bit 15 = MIDI CC
   (never set together with 0x4000). */
#define STEPMOD_SRC 0x4000u
#define STEPMOD_SRC_MASK 0xc000u
#define STEPMOD_IS_SRC(code) (((code) & STEPMOD_SRC_MASK) == STEPMOD_SRC)
#define STEPMOD_SRC_SEQ(code) ((code) & 0x1fu)
#define STEPMOD_SRC_GLIDE(code) (((code) >> 5) & 0x1fu)
#define STEPMOD_SRC_CODE(seq, glide) (STEPMOD_SRC | ((uint32_t)(glide) << 5) | (uint32_t)(seq))
#define STEPMOD_GLIDES 21u

/* In the J3 block at J3_STEPMOD (zeroed at boot). */
struct stepmod {
    uint32_t mask;                              /* bit n - 1: sequence n is MOD. Written by bank 1 (seqfix.c sm_mode) at
                                                   every send of a cell's mode to the engine: switch, load, copy, paste,
                                                   UNDO, New; read by the player (audio) and the source */
    uint32_t _r0;
    struct {
        uint8_t *seq;                           /* the engine's sequence object (bank 1 seq_play, every block it plays) */
        uint32_t _r;
        int64_t now;                            /* its time this block, through the Groove (seqfix.c) */
    } s[STEPMOD_SEQS];
    /* bank 2 only (stepmod.c): the MOD editor */
    const void *roll_vt[16];                    /* the piano roll widget's vtable, four slots ours */
    const void *view_vt[32];                    /* the piano view's vtable, its message slot ours */
    int32_t sel;                                /* the selected step */
    int32_t acc;                                /* knob counts not yet a value step */
    int32_t last;                               /* the drag: the step it was last on (-1: none) */
    int32_t fid;                                /* the drag's finger + 1 (0: none) */
    int32_t shown;                              /* what the roll last drew: playhead step, values' version */
    uint32_t ver;                               /* + 1 at every edit and selection change */
    uint16_t sync_id;                           /* a cell whose changes the engine has not had yet (0: none;
                                                   stepmod.c flush) */
    uint8_t sync_layer;
    uint8_t eu_knob;                            /* 1: the last GUI frame saw a EUCLID sequence (stepmod_frame: one
                                                   more eu_knobs call once none is left puts Step Count's top back) */
    uint32_t drawn;                             /* the version last drawn */
    uint32_t g4_prev;                           /* G4: what the roll showed after the last frame (roll_sig), 0 = unknown */
    uint32_t g4_cur;                            /* ... after this one (0 until the roll's tick this frame) */
    uint8_t g4_req;                             /* a "redraw me" the roll had before the view's tick set it again */
    uint8_t _g4[3];
};
_Static_assert(sizeof(struct stepmod) <= J3_STEPMOD_BYTES, "struct stepmod outgrew its J3 slot");
/* 2.6, stepmod.c struct smq: the MOD editor's changes waiting for the engine, in the last bytes of euclid.c's J3 slot
   (euclid.c checks that struct euclid leaves them) */
#define STEPMOD_SMQ_BYTES 0xa8u

/* the mask's bit of cell k. Two tasks write it (2.8: a .seq's exchange does in the audio task), so it is written with an
   exclusive pair: neither loses the other's bit (an exception clears the monitor, the store then fails, again). The
   SDRAM's MPU region is not shareable (0x08044136): the core's own monitor does it, as for fxsend.c's LFO flags */
static inline void stepmod_mark(uint32_t *mask, unsigned k, uint32_t mode)
{
    uint32_t v, failed;
    do {
        __asm__ volatile("ldrex %0, [%1]" : "=&r"(v) : "r"(mask) : "memory");
        v = mode == STEPMOD_MODE ? v | 1u << k : v & ~(1u << k);
        __asm__ volatile("strex %0, %1, [%2]" : "=&r"(failed) : "r"(v), "r"(mask) : "memory");
    } while (failed);
}

/* seq_play's MOD test, every block a sequence plays (bank 2: ratchet_play.c rt_fast, from bank 1 seqfix.c). k = the
   sequence's cell (row << 2 | col, < 16). 1 = it is MOD: its clock kept for the source, the player is not called. */
static inline int stepmod_play(struct stepmod *m, unsigned k, uint8_t *seq, const int64_t *now)
{
    if (!(m->mask >> k & 1u))
        return 0;
    m->s[k].seq = seq;
    m->s[k].now = *now;
    return 1;
}

/* Bank 2 (stepmod.c). Both are 0 without the J3 block. */
uint32_t stepmod_mask(void);                    /* the MOD sequences now (bit n - 1 = sequence n) */
int stepmod_value(unsigned seq);                /* sequence `seq` (1..16)'s step now: its value 0..127 in bits 0..7 (held
                                                   for the step), the step's number in bits 8..30 (a change = a new step);
                                                   -1 when it is not MOD, not playing, or seq is 0 / out of range */
#endif
