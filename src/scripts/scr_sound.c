/*
 * SCRIPT's engine (2.13): what the scripts hear. Inside: scr_eng.h.
 *
 * A pad's sound is its mix after its voices and its live input, before its insert (insert_dsp.c ins_marked -> scr_tap),
 * left and right halved together. A script has it one block late: seqsrc_tick is before the pads. The pad needs a mix
 * buffer of its own for that while it is heard, as it does for its second filter, and gets it the same way: by the
 * marks of padfx_dsp.h, with one more of its own (insert.h SCR_FADE).
 *
 * A pad gives only what the scripts that hear it read (script_engine.want).
 */
#include <stdint.h>
#include "scripts/scr_eng.h"
#include "padfx/padfx_dsp.h"

/* (nothing that gcc would make a memset or a memcpy of: test_bank2.py) */
#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")

/* insert.c's bank, in master.c's block */
#define INSERT_BANK_AT (0x56800u + 0xb000u)
struct insert_bank {
    uint32_t magic, scan;
    struct ins_set set[PADS];
    struct ins_state state[PADS];
};

/* the first word of a struct ins_state: its bytes `type` and `fade` at once */
typedef uint32_t __attribute__((may_alias)) marks_t;
#define MARK_FADE(bit) ((marks_t)(bit) << 24)
_Static_assert(__builtin_offsetof(struct ins_state, type) == 0, "marks_t");
_Static_assert(__builtin_offsetof(struct ins_state, fade) == 3, "marks_t");

/* ---- the marks ---- */

/* the pad renders into a buffer of its own, and its sound is given to scr_tap */
static void mark_pad(struct insert_bank *bank, unsigned q)
{
    volatile marks_t *marks = (volatile marks_t *)(void *)&bank->state[q];
    *marks |= MARK_FADE(SCR_FADE) | PFX_TYPE;
    if (bank->set[q].type == INS_OFF)
        bank->set[q].model |= PFX_MODEL;
}

/* .. no longer, but for its second filter or its delay */
static void unmark_pad(struct insert_bank *bank, unsigned q)
{
    volatile marks_t *marks = (volatile marks_t *)(void *)&bank->state[q];
    *marks &= ~MARK_FADE(SCR_FADE);
    if (*marks & MARK_FADE(PFX_FADE))
        return;
    *marks &= ~(marks_t)PFX_TYPE;
    if (bank->set[q].type == INS_OFF)
        bank->set[q].model &= (uint8_t)~PFX_MODEL;
}

/* the inserts' block: it is there for good once it has its magic */
static __attribute__((noinline)) struct insert_bank *find_bank(void)
{
    uint8_t *master = master_block_b2();
    struct insert_bank *bank = (struct insert_bank *)(void *)(master + INSERT_BANK_AT);
    return master && bank->magic == INS_MAGIC ? bank : 0;
}

/* In every block: the settings' own tick and an edit write the same bytes */
void scr_mark_pads(struct script_engine *e)
{
    if (__builtin_expect(!e->bank, 0)) {
        e->bank = find_bank();
        if (!e->bank)
            return;
    }
    for (uint32_t left = e->heard_pads; left; left &= left - 1u)
        mark_pad(e->bank, (unsigned)__builtin_ctz(left));
    e->marked_pads = e->heard_pads;
}

void scr_forget_pads(struct script_engine *e)
{
    for (uint32_t left = e->marked_pads & ~(uint32_t)e->heard_pads; left; left &= left - 1u)
        unmark_pad(e->bank, (unsigned)__builtin_ctz(left));
    e->marked_pads &= e->heard_pads;
}

/* ---- what a block gives ---- */

/* the sum of (l + r)^2 over a block, 8 frames a turn */
static float energy_of_two(const float *l, const float *r)
{
    float a = 0.0f, b = 0.0f, c = 0.0f, d = 0.0f;
    int turns = BLOCK_FRAMES / 8;
    __asm__("1: vldmia %1!, {s0-s7}\n\t"
            "vldmia %2!, {s8-s15}\n\t"
            "vadd.f32 s0, s0, s8\n\t"
            "vadd.f32 s1, s1, s9\n\t"
            "vadd.f32 s2, s2, s10\n\t"
            "vadd.f32 s3, s3, s11\n\t"
            "vfma.f32 %3, s0, s0\n\t"
            "vadd.f32 s4, s4, s12\n\t"
            "vfma.f32 %4, s1, s1\n\t"
            "vadd.f32 s5, s5, s13\n\t"
            "vfma.f32 %5, s2, s2\n\t"
            "vadd.f32 s6, s6, s14\n\t"
            "vfma.f32 %6, s3, s3\n\t"
            "vadd.f32 s7, s7, s15\n\t"
            "subs %0, #1\n\t"
            "vfma.f32 %3, s4, s4\n\t"
            "vfma.f32 %4, s5, s5\n\t"
            "vfma.f32 %5, s6, s6\n\t"
            "vfma.f32 %6, s7, s7\n\t"
            "bne 1b"
            : "+r"(turns), "+r"(l), "+r"(r), "+t"(a), "+t"(b), "+t"(c), "+t"(d)
            :
            : "cc", "memory", "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7",
              "s8", "s9", "s10", "s11", "s12", "s13", "s14", "s15");
    return a + b + (c + d);
}

/* .. of l^2 */
static float energy_of_one(const float *l)
{
    float a = 0.0f, b = 0.0f, c = 0.0f, d = 0.0f;
    int turns = BLOCK_FRAMES / 8;
    __asm__("1: vldmia %1!, {s0-s7}\n\t"
            "subs %0, #1\n\t"
            "vfma.f32 %2, s0, s0\n\t"
            "vfma.f32 %3, s1, s1\n\t"
            "vfma.f32 %4, s2, s2\n\t"
            "vfma.f32 %5, s3, s3\n\t"
            "vfma.f32 %2, s4, s4\n\t"
            "vfma.f32 %3, s5, s5\n\t"
            "vfma.f32 %4, s6, s6\n\t"
            "vfma.f32 %5, s7, s7\n\t"
            "bne 1b"
            : "+r"(turns), "+r"(l), "+t"(a), "+t"(b), "+t"(c), "+t"(d)
            :
            : "cc", "memory", "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7");
    return a + b + (c + d);
}

/* the highest |l + r| of 4 x `turns` frames */
SCR_INLINE float highest_of_two(const float *l, const float *r, int turns)
{
    float highest = 0.0f;
    __asm__("1: vldmia %1!, {s0-s3}\n\t"
            "vldmia %2!, {s4-s7}\n\t"
            "vadd.f32 s0, s0, s4\n\t"
            "vadd.f32 s1, s1, s5\n\t"
            "vadd.f32 s2, s2, s6\n\t"
            "vadd.f32 s3, s3, s7\n\t"
            "vabs.f32 s0, s0\n\t"
            "vabs.f32 s1, s1\n\t"
            "vabs.f32 s2, s2\n\t"
            "vabs.f32 s3, s3\n\t"
            "subs %0, #1\n\t"
            "vmaxnm.f32 s0, s0, s1\n\t"
            "vmaxnm.f32 s2, s2, s3\n\t"
            "vmaxnm.f32 s0, s0, s2\n\t"
            "vmaxnm.f32 %3, %3, s0\n\t"
            "bne 1b"
            : "+r"(turns), "+r"(l), "+r"(r), "+t"(highest)
            :
            : "cc", "memory", "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7");
    return highest;
}

/* .. |l| */
SCR_INLINE float highest_of_one(const float *l, int turns)
{
    float highest = 0.0f;
    __asm__("1: vldmia %1!, {s0-s3}\n\t"
            "vabs.f32 s0, s0\n\t"
            "vabs.f32 s1, s1\n\t"
            "vabs.f32 s2, s2\n\t"
            "vabs.f32 s3, s3\n\t"
            "subs %0, #1\n\t"
            "vmaxnm.f32 s0, s0, s1\n\t"
            "vmaxnm.f32 s2, s2, s3\n\t"
            "vmaxnm.f32 s0, s0, s2\n\t"
            "vmaxnm.f32 %2, %2, s0\n\t"
            "bne 1b"
            : "+r"(turns), "+r"(l), "+t"(highest)
            :
            : "cc", "memory", "s0", "s1", "s2", "s3");
    return highest;
}

/* the highest of 4 x `turns` frames, one channel (r 0) or two */
SCR_INLINE double peak_of(const float *l, const float *r, int turns)
{
    return (double)(r ? highest_of_two(l, r, turns) * 0.5f : highest_of_one(l, turns));
}

SCR_INLINE double higher(double a, double b)
{
    return a > b ? a : b;
}

SCR_INLINE float square_root(float x)
{
    __asm__("vsqrt.f32 %0, %0" : "+t"(x));
    return x;
}

/* A pad is two parts of the engine, its Clip / Slicer one and its Sample one, and may sound with both in a block (it
   was made another kind while it sounded). `again`: this is the second. The energies and the samples add up, and the
   higher peak counts */
static void take_level(struct pad_sound *sound, const float *l, const float *r, unsigned again)
{
    float energy = r ? energy_of_two(l, r) * 0.25f : energy_of_one(l);
    if (again)
        energy += sound->energy;
    sound->energy = energy;
    sound->level = (double)square_root(energy * (1.0f / BLOCK_FRAMES));
}

static void take_peak(struct pad_sound *sound, const float *l, const float *r, unsigned again)
{
    const double peak = peak_of(l, r, BLOCK_FRAMES / 4);
    sound->peak = again ? higher(sound->peak, peak) : peak;
}

/* the highest of each of `size` equal pieces of the block */
static __attribute__((noinline)) void take_points(double *points, unsigned size, const float *l, const float *r,
                                                  unsigned again)
{
    const unsigned frames = BLOCK_FRAMES / size;
    for (; size; size--) {
        const double peak = peak_of(l, r, (int)frames / 4);
        *points = again ? higher(*points, peak) : peak;
        points++;
        l += frames;
        if (r)
            r += frames;
    }
}

static __attribute__((noinline)) void take_samples(double *samples, const float *l, const float *r, unsigned again)
{
    if (again) {
        for (unsigned i = 0; i < BLOCK_FRAMES; i++)
            samples[i] += (double)(r ? (l[i] + r[i]) * 0.5f : l[i]);
        return;
    }
    if (r) {
#pragma GCC unroll 4
        for (unsigned i = 0; i < BLOCK_FRAMES; i++)
            samples[i] = (double)((l[i] + r[i]) * 0.5f);
        return;
    }
#pragma GCC unroll 4
    for (unsigned i = 0; i < BLOCK_FRAMES; i++)
        samples[i] = (double)l[i];
}

/* Audio task, a pad with SCR_FADE: its mix (r 0: one channel). `set` is one of the bank's sixteen (insert.c process) */
void scr_tap(const struct ins_set *set, const float *l, const float *r, int frames)
{
    struct script_engine *e = scr_engine(j3_block_b2());
    if (!e || !e->bank || frames != BLOCK_FRAMES)
        return;
    const unsigned q = (unsigned)(set - e->bank->set);
    if (q >= PADS)
        return;
    struct pad_sound *sound = &e->sound[q];
    const unsigned want = e->want[q], again = e->sounded_pads >> q & 1u;
    e->sounded_pads |= (uint16_t)(1u << q);
    if (want & SC_U_LEVEL)
        take_level(sound, l, r, again);
    if (want & SC_U_PEAK)
        take_peak(sound, l, r, again);
    if (want & WANT_8)
        take_points(sound->points_8, 8, l, r, again);
    if (want & WANT_16)
        take_points(sound->points_16, 16, l, r, again);
    if (want & WANT_32)
        take_points(sound->points_32, 32, l, r, again);
    if (want & SC_U_SAMPLES)
        take_samples(sound->samples, l, r, again);
}
