/*
 * EQ points 5 to 60 on the master EQ (eqx.c, bank 2; its three bank-1 hooks: eqx_thunk.S and savexml.c). Original
 * 1010music Blackbox, firmware 3.1.9.
 *
 * Points 1-4 stay stock's: the EQ record's parameters 0x118..0x12b (gain, frequency, Q, on, type x 4), its own audio
 * stage (vtable 0x080cfc40, process FUN_08047600) and its own screen code. Points 5-60 live in one block of DTCM, the
 * core's zero-wait RAM, taken from the top of stock's DTCM pool: patches/master.py lowers that pool's limit
 * (FUN_080443a8, cmp.w r2, #0x1f800 @0x080443c6) to EQX_POOL_END; 2.5: to fx34.h FX34_POOL_END, 4 KB lower, for FX3 /
 * FX4's buses. The pool holds 0xea30 bytes after boot (emulated), so it keeps 0xddd0 free; what does not fit there goes
 * on to malloc, then SDRAM, as it always did.
 *
 * Written by three tasks: the GUI (edits, on the EQ screen), the disk task (project load) and the audio task (its own
 * part only). The block's first word is cleared by bank 1 whenever the EQ record is reset to its defaults (New, every
 * Load, boot: eqx_thunk.S), so the next use starts it clean.
 */
#ifndef EQX_H
#define EQX_H
#include <stdint.h>

#define EQX_BASE      0x2001D800u   /* DTCM: [EQX_BASE, EQX_BASE + EQX_BYTES) */
#define EQX_BYTES     0x2000u
#define EQX_POOL_END  0x1D800u      /* stock's DTCM pool ended here up to 2.4 (stock: 0x1F800; 0x1F800..0x20000 is the main
                                       stack's); 2.5: FX3 / FX4's buses below it (fx34.h), the pool ends below them */
#define EQX_MAGIC     0x36585145u   /* "EQX6" */
#define EQX_SLOTS     56            /* points 5..60 */
#define EQX_MAX       60
#define EQX_MIN       2             /* "-" never leaves fewer points in use */
#define EQX_COLS      320           /* the EQ graph's columns */
#define EQX_CURVE     0x51c         /* stock's per-point curve object (FUN_080ab068): 5 coefficients, 320 dB values */

struct eqx_pt {                     /* one point, as the knobs hold it (the spec's 16-byte record) */
    int32_t freq;                   /* 0..1000: 20 Hz * 2^(10 * freq / 1000) (stock FUN_08060640) */
    int32_t gain;                   /* -24000..24000 milli-dB */
    int32_t q;                      /* 0..1000: 0.1 * 2^(7.5 * q / 1000) (stock FUN_080606c0) */
    uint8_t type;                   /* 0 None, 1 L Cut, 2 L Shelf, 3 Param, 4 H Shelf, 5 H Cut (stock's list, 0x11c) */
    uint8_t used;
    uint8_t gen;                    /* bumped when the point is created: the audio task starts its filter clean */
    uint8_t pad;
};

struct eqx_set {                    /* what the audio task reads: written whole by a publisher, then swapped in */
    float c[EQX_SLOTS][5];          /* b0 b1 b2 a1 a2: y = b0 x + s1; s1 = b1 x - a1 y + s2; s2 = b2 x - a2 y */
    uint8_t on[EQX_SLOTS];
    uint8_t gen[EQX_SLOTS];
    uint32_t stamp;                 /* one more at every publish */
    uint8_t n_on, pad[3];           /* slots on */
};

struct eqx {
    uint32_t magic;                 /* 0: start clean at the next use (bank 1 clears it) */
    int32_t sel;                    /* GUI: the selected extra point, -1 = one of stock's four */
    uint8_t used;                   /* points in use (0..56) */
    uint8_t gui_all;                /* GUI: recompute the whole curve */
    uint8_t gui_merge;              /* GUI: the drawn sum needs this curve added again */
    uint8_t touch;                  /* GUI: what the finger on the graph is doing (eqx.c TOUCH_*) */
    int32_t tx, ty;                 /* GUI: where it went down */
    uint8_t edited;
    uint8_t gone;                   /* stock's points 1-4 that "-" removed (bit i; None and not counted) */
    uint8_t pad[2];
    volatile uint32_t pub;          /* the set the audio task reads (0 / 1) */
    struct eqx_pt pt[EQX_SLOTS];
    struct eqx_set set[2];
    float cur[EQX_SLOTS][5];        /* audio: the coefficients in use, gliding to the set's */
    float st[EQX_SLOTS][4];         /* audio: L s1 s2, R s1 s2 */
    uint8_t run[EQX_SLOTS], seen[EQX_SLOTS];   /* audio: run bit 0 the slot's filter runs, bit 1 it has settled */
    uint32_t astamp;                /* audio: the set stamp it last went through */
    uint8_t nrun, apad[3];          /* audio: slots still running (gliding out); apad[0]: one past the last of them */
    float sum[EQX_COLS];            /* GUI: the extra points' response, dB, summed */
    float resp[EQX_COLS];           /* GUI: the selected extra point's response, dB (its share of sum) */
};
_Static_assert(sizeof(struct eqx) <= EQX_BYTES, "struct eqx outgrew its DTCM block");
_Static_assert(EQX_BASE + EQX_BYTES == 0x20000000u + 0x1F800u, "the block ends where stock's pool used to");
_Static_assert(EQX_BASE == 0x20000000u + EQX_POOL_END, "the block starts where the pool ended up to 2.4");

#endif
