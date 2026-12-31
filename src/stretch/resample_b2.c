/*
 * Stock's four-point resampler where it still ran one channel after the other (CYBERBOX 2.10): the reverb's way down to
 * 29.8 kHz and back up, and a pitched stereo Clip / Slicer segment. The same result bit for bit, fewer cycles. Original
 * 1010music Blackbox, firmware 3.1.9. Flash bank 2; it calls stock at fixed addresses and gran_b2.c's rs2.
 *
 * Reached from stock's own bytes, rewritten in place (patches/fx2.py, patches/filter.py), which ask b2_live() and without
 * bank 2 go on with stock's calls:
 *  - rs_obj_b2   FUN_08075b94, whole: a resampler object (rate, place, the samples waiting) is given a block and fills
 *                another. The reverb's process has two, called @0x0806314a (down, one channel) and @0x080631c4 /
 *                @0x080632e6 (up, two);
 *  - clip_pair_b2   the two calls of the kernel in the clip reader FUN_080662e4 (@0x080663ec, @0x08066404).
 *
 * Both channels start from the same place and move alike, so one pass does them (rs2), as the grains' (gran_b2.c, where
 * the arithmetic and its limits are explained); rs1 is the same for one channel. Every sample's operations are stock's,
 * in stock's order; only independent work is interleaved. What rs2 / rs1 do not take (a rate or a place out of range,
 * an output on what is read) runs stock's kernels. The loops' bodies are scheduled by tools/gen_gran.py. Proof:
 * test_resample.py.
 */
#include <stdint.h>

struct sbuf {                   /* stock's block of samples */
    int32_t cap, len;
    float *l, *r;
    uint8_t silent, stereo;
};
struct rsobj {
    float rate, phase;          /* source samples a frame; the place between two of them */
    struct sbuf in;             /* + 8: the samples waiting */
};

#define FN(a, r, ...) ((r (*)(__VA_ARGS__))((a) | 1))
#define fw_append FN(0x0804dec0, void, struct sbuf *, const struct sbuf *)     /* a block after what waits */
#define fw_drop FN(0x0804dfac, void, struct sbuf *, int)                       /* the first n taken away */
#define fw_frames FN(0x0804d8e8, int, const struct sbuf *)
#define fw_set_len FN(0x0804d8d0, void, struct sbuf *, int)
#define fw_pair FN(0x0804d9c0, void, struct sbuf *, float **, float **)
#define fw_mono FN(0x0804d904, float *, struct sbuf *)                         /* to read; */
#define fw_mono_out FN(0x0804d934, float *, struct sbuf *)                     /* to write */
/* src, its end, used, phase (in and out), dst, n: one channel; the second also counts the frames it wrote */
#define fw_kernel FN(0x080603ec, void, const float *, int, int *, float *, float *, int, float)
#define fw_kernel_n FN(0x08060490, void, const float *, int, int *, float *, float *, int, int *, float)

float *rs2(const float *srcl, const float *srcr, float *outl, float *outr, float rate, float ph, int end, int n, int *at,
           float *phase);       /* gran_b2.c */

/* FUN_08060490: n frames (> 0) from the place ph, or fewer when the index reaches end (stock: index + 4 >= its limit);
   *at = the index, *phase = the place. -> one past the last frame written. Compared as an address, as rs2 */
__attribute__((naked, noinline)) static float *rs1(const float *src __attribute__((unused)), float *out __attribute__((unused)),
                                                   int end __attribute__((unused)), int n __attribute__((unused)),
                                                   float rate __attribute__((unused)), float ph __attribute__((unused)),
                                                   int *at __attribute__((unused)), float *phase __attribute__((unused)))
{
    __asm__ volatile(
        "push    {r4-r6, lr}\n"
        "mov     r6, r0\n"
        "add.w   r2, r0, r2, lsl #2\n"        /* the source at end */
        "b       1f\n"
        ".balign 8\n"
    "1:\n"                                    /* a new index: its four samples read */
        /* gen_gran rs1: tools/gen_gran.py writes these lines */
        "vldr s2, [r0, #8]\n"
        "vmul.f32 s12, s1, s1\n"
        "vldr s3, [r0, #12]\n"
        "vadd.f32 s14, s1, s0\n"
        "vldr s4, [r0]\n"
        "vsub.f32 s3, s3, s2\n"
        "vldr s5, [r0, #4]\n"
        "vsub.f32 s2, s2, s4\n"
        "vsub.f32 s10, s4, s5\n"
        "vsub.f32 s3, s3, s4\n"
        "vcvt.s32.f32 s11, s14\n"
        "vadd.f32 s3, s3, s5\n"
        "vmov r4, s11\n"
        "vcvt.f32.s32 s11, s11\n"
        "vsub.f32 s10, s10, s3\n"
        "add.w r0, r0, r4, lsl #2\n"
        "vmul.f32 s13, s3, s1\n"
        "vmul.f32 s15, s10, s12\n"
        "vfma.f32 s15, s12, s13\n"
        "vfma.f32 s15, s2, s1\n"
        "vsub.f32 s1, s14, s11\n"
        "vadd.f32 s15, s15, s5\n"
        "vstr s15, [r1]\n"
        "add.w r1, r1, #4\n"
        /* gen_gran end */
        "cbz     r4, 2f\n"                    /* r4: how far the index moved */
        "cmp     r0, r2\n"
        "bhs     3f\n"
        "subs    r3, #1\n"
        "bne.w   1b\n"
    "3:\n"
        "subs    r0, r0, r6\n"
        "ldrd    r5, r6, [sp, #16]\n"
        "asrs    r0, r0, #2\n"
        "str     r0, [r5]\n"
        "mov     r0, r1\n"
        "vstr    s1, [r6]\n"
        "pop     {r4-r6, pc}\n"
        ".balign 8\n"
    "2:\n"
        "subs.w  r3, r3, #1\n"
        "beq.w   3b\n"
    "4:\n"                                    /* the same index: the same terms */
        /* gen_gran rs1_same: tools/gen_gran.py writes these lines */
        "vmul.f32 s12, s1, s1\n"
        "vmul.f32 s13, s3, s1\n"
        "vadd.f32 s14, s1, s0\n"
        "vmul.f32 s15, s10, s12\n"
        "vcvt.s32.f32 s11, s14\n"
        "vfma.f32 s15, s12, s13\n"
        "vmov r4, s11\n"
        "vcvt.f32.s32 s11, s11\n"
        "vfma.f32 s15, s2, s1\n"
        "add.w r0, r0, r4, lsl #2\n"
        "vsub.f32 s1, s14, s11\n"
        "vadd.f32 s15, s15, s5\n"
        "vstr s15, [r1]\n"
        "add.w r1, r1, #4\n"
        /* gen_gran end */
        "cbnz    r4, 5f\n"
        "subs    r3, #1\n"
        "bne.w   4b\n"
        "b       3b\n"
    "5:\n"
        "cmp     r0, r2\n"
        "bhs     3b\n"
        "subs    r3, #1\n"
        "bne.w   1b\n"
        "b       3b\n");
}

/* a[na] and b[nb] (words) do not overlap */
static inline __attribute__((always_inline)) int apart(const void *a, int na, const void *b, int nb)
{
    return (uintptr_t)a + 4u * (uint32_t)na <= (uintptr_t)b || (uintptr_t)b + 4u * (uint32_t)nb <= (uintptr_t)a;
}

/* a rate and a place the fast loops take: the whole part taken every frame (stock: only from 1.0 up) is 0 below 1.0, and
   x - 0 is x; no NaN, no infinity, no step past what an int holds */
static inline __attribute__((always_inline)) int in_range(float rate, float ph, int n)
{
    return n > 0 && rate > 0.0f && rate < 65536.0f && ph >= 0.0f && ph < 65536.0f;
}

/* both channels from *phase; *used, *phase as stock's second call leaves them -> frames written */
static int pair(float *const s[2], float *const d[2], float rate, int end, int n, int *used, float *phase)
{
    float ph = *phase;
    int read = (end > 0 ? end : 0) + 4;                 /* the kernel reads s[0 .. read - 1] at most */
    if (in_range(rate, ph, n) && apart(d[0], n, s[0], read) && apart(d[0], n, s[1], read) && apart(d[1], n, s[0], read)
        && apart(d[1], n, s[1], read) && apart(d[0], n, d[1], n))
        return (int)(rs2(s[0], s[1], d[0], d[1], rate, ph, end - 4, n, used, phase) - d[0]);
    int made;
    fw_kernel(s[0], end, used, &ph, d[0], n, rate);
    fw_kernel_n(s[1], end, used, phase, d[1], n, &made, rate);
    return made;
}

int rs_obj_b2(struct rsobj *o, const struct sbuf *in, struct sbuf *out)
{
    fw_append(&o->in, in);
    int end = o->in.len, used, made, n;
    if (o->in.stereo) {
        float *s[2], *d[2], ph;
        fw_pair(&o->in, &s[0], &s[1]);
        fw_pair(out, &d[0], &d[1]);
        n = fw_frames(out);
        ph = o->phase;
        made = pair(s, d, o->rate, end, n, &used, &ph);
        fw_set_len(out, made);
        o->phase = ph;
    } else {
        const float *s = fw_mono(&o->in);
        float *d = fw_mono_out(out);
        n = fw_frames(out);
        if (in_range(o->rate, o->phase, n) && apart(d, n, s, (end > 0 ? end : 0) + 4))
            made = (int)(rs1(s, d, end - 4, n, o->rate, o->phase, &used, &o->phase) - d);
        else
            fw_kernel_n(s, end, &used, &o->phase, d, n, &made, o->rate);
        fw_set_len(out, made);
    }
    fw_drop(&o->in, used);
    return 1;
}

/* f: FUN_080662e4's frame. [4], [5] the two channels read, [6], [7] the two written, [18] the frames, [19] used, [20] the
   segment's place between two samples */
void clip_pair_b2(void **f, int end, float rate)
{
    pair((float *const *)(f + 4), (float *const *)(f + 6), rate, end, (int)(uintptr_t)f[18], f[19], f[20]);
}
