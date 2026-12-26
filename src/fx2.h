/* The reverb slot's Room (fx2_room.c, bank 2) and the slot itself (fx2.c, bank 1) share these. */
#ifndef FX2_H
#define FX2_H
#include <stdint.h>

#define FS 29800.0f              /* the reverb's own rate */

static inline float exp2_fast(float x)
{
    if (x < -30.0f)
        return 0.0f;
    int i = (int)x - (x < 0.0f);
    float f = x - (float)i, p = 1.0f + f * (0.6565f + f * 0.3435f);
    union { float f; uint32_t u; } v = {p};
    v.u += (uint32_t)i << 23;
    return v.f;
}

/* the plate's buffers: state word index, floats */
static const struct { uint8_t word; uint16_t len; } bufs[12] = {
    {0x08, 512}, {0x0b, 512}, {0x0e, 512}, {0x11, 512}, {0x14, 1024}, {0x19, 1024},
    {0x1e, 8192}, {0x21, 8192}, {0x25, 8192}, {0x27, 8192}, {0x29, 8192}, {0x2b, 8192},
};
#define BUF(state, i) (*(float **)((uint32_t *)(state) + bufs[i].word))

struct fx2_state {
    uint32_t magic, alg;
    uint32_t er_pos;
    uint16_t in_ap_pos[4], line_pos[8];
    uint8_t line_ap_pos[8];
    float lp[8];
    uint32_t lfo[4];             /* modulation phases (32-bit wrap = one cycle) */
    uint32_t step;               /* 2.6, bank 2: a Type switch under way, STEP_TAG | the step (fx2_room.c rv_core_b2) */
};
#define S ((volatile struct fx2_state *)0x38800a00u)
_Static_assert(sizeof(struct fx2_state) <= 0x60u, "fx2's state runs into fxout.c's at 0x38800a60");
#define MAGIC 0x46583233u        /* "FX23": bumped with the layout */

enum { ALG_PLATE, ALG_ROOM, ALGS };

/* Room's own settings (3.1.m), shown only when Type is Room (munchi_list filters the page): the knob screen has 8 slots,
   Type + Decay + Damping + Predelay leave four. All 0..100 %. */
#define P_SIZE  0x1d7            /* line lengths x 0.5 .. x 2 (50 % = as designed) */
#define P_MOD   0x1d8            /* wobble depth 0 .. 20 samples (30 % = 6, as designed) */
#define P_EARLY 0x1d9            /* early reflections 0 .. 0.5 (50 % = 0.25, as designed) */
#define P_WIDTH 0x1da            /* tail stereo width, mid/side 0 .. 1 (100 % = as designed) */

struct room_params {
    float size, mod, early, width;
};

/* One block of Room at 29.8 kHz on the plate's own buffers: mono in, stereo out. Leaf DSP in bank 2: no calls out. */
void room(float *state, const float *in, float *outl, float *outr, int n, const struct room_params *rp);

#endif
