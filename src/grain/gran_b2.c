/*
 * Bank 2 half of gran_thunk.S (CYBERBOX 2.8): stock's grain renderer FUN_08057db8 (one grain, one block; the granular
 * voice @0x08058086 calls it 8 times a note) with fewer cycles and the same result bit for bit. Reached only with
 * b2_live(); without bank 2 stock's own function runs. It took over from 2.5's gran_rs_b2 (the resampler alone).
 *
 * It makes stock's calls with stock's arguments in stock's order (the reader, the grain's restart, the object's getters),
 * and every float operation, load and store stock makes for a sample, each value's in stock's order; only independent
 * work is interleaved:
 *  - the resampler (rs2): both channels in one pass, the next phase worked out while the four-point kernel runs; the
 *    terms made of the four source samples alone are kept while the source index stays (a grain pitched down);
 *  - the mix (mix4): 4 frames a pass, both channels, and the window's index stepped by an add and an add-with-carry
 *    where stock divides for every frame.
 * Both need outputs that do not overlap what they read, and numbers in a range where the arithmetic is proved below.
 * Anything else (never seen on a project) runs stock's own resampler, or stock's mix loop kept here as mix_stock.
 *
 * The two loops' bodies are scheduled by tools/gen_gran.py. Proof: tools/diff_gran.py (random grains against stock's
 * function), test_gran.py, test_granclip.py. Stack: 96 bytes a level (stock's 104); mix4 and rs2 are leaves.
 */
#include <stdint.h>

typedef struct {
    uint8_t on, _1[7];
    int64_t pos;                /* +8 where the reader starts in the sample */
    uint8_t _10[16];
    float phase, rate;          /* +0x20 between two source samples; source samples a frame */
    int32_t delay, left;        /* +0x28 frames before it starts; frames it still has */
    int32_t wpos, wlen;         /* +0x30 where it is in its window; its length */
    float pan;
} grain;

/* stock's functions */
#define FN(a, r, ...) ((r (*)(__VA_ARGS__))((a) | 1))
#define frames FN(0x0804d8e8, int, void *)                               /* a stereo buffer's length */
#define channels FN(0x0804d9c0, void, void *, float **, float **)        /* and its two channels */
#define reader FN(0x08063608, void, void *, float *, float *, int, int)
#define resampler FN(0x080603ec, void, const float *, int, int *, float *, float *, int, float)
#define pan_left FN(0x08061730, float, float)
#define pan_right FN(0x08061778, float, float)
#define restart FN(0x08057ab0, void, void *, void *, void *, int, int, grain *)
#define WINDOW 0x080d26acu                                               /* 8,192 floats */

/* out += in * window * gain, both channels, 4 frames a pass then one at a time. index:frac is the window's index as a
   64-bit fixed-point number (index = the table's address / 4 + the entry), step:sfrac what it moves a frame */
__attribute__((naked)) void mix4(const float *inl __attribute__((unused)), const float *inr __attribute__((unused)),
                                        float *outl __attribute__((unused)), float *outr __attribute__((unused)),
                                        float gl __attribute__((unused)), float gr __attribute__((unused)),
                                        uint32_t frac __attribute__((unused)), uint32_t index __attribute__((unused)),
                                        uint32_t sfrac __attribute__((unused)), uint32_t step __attribute__((unused)),
                                        int n __attribute__((unused)))
{
    __asm__ volatile(
        "push    {r4-r9, sl, lr}\n"
        "vpush   {d8-d10}\n"
        "ldrd    r4, r5, [sp, #56]\n"         /* frac, index */
        "ldrd    r6, r7, [sp, #64]\n"         /* sfrac, step */
        "ldr     r9, [sp, #72]\n"             /* n */
        "lsrs    r8, r9, #2\n"
        "beq     3f\n"
        ".balign 8\n"
    "1:\n"
        /* gen_gran mix4: tools/gen_gran.py writes these lines */
        "lsl.w r12, r5, #2\n"
        "adds r4, r4, r6\n"
        "adc.w r5, r5, r7\n"
        "vldr s2, [r12]\n"
        "lsl.w lr, r5, #2\n"
        "adds r4, r4, r6\n"
        "adc.w r5, r5, r7\n"
        "vldr s7, [lr]\n"
        "lsl.w r12, r5, #2\n"
        "adds r4, r4, r6\n"
        "adc.w r5, r5, r7\n"
        "vldr s3, [r0, #0]\n"
        "lsl.w lr, r5, #2\n"
        "vldr s4, [r1, #0]\n"
        "vldr s8, [r0, #4]\n"
        "vmul.f32 s3, s3, s2\n"
        "vldr s9, [r1, #4]\n"
        "vmul.f32 s4, s4, s2\n"
        "vldr s12, [r12]\n"
        "vmul.f32 s8, s8, s7\n"
        "vldr s13, [r0, #8]\n"
        "vmul.f32 s9, s9, s7\n"
        "vldr s14, [r1, #8]\n"
        "adds r4, r4, r6\n"
        "vldr s17, [lr]\n"
        "vmul.f32 s13, s13, s12\n"
        "vldr s18, [r0, #12]\n"
        "vmul.f32 s14, s14, s12\n"
        "vldr s19, [r1, #12]\n"
        "adc.w r5, r5, r7\n"
        "vmul.f32 s18, s18, s17\n"
        "vldr s5, [r2, #0]\n"
        "vmul.f32 s19, s19, s17\n"
        "vldr s6, [r3, #0]\n"
        "vldr s10, [r2, #4]\n"
        "vfma.f32 s5, s3, s0\n"
        "vldr s11, [r3, #4]\n"
        "vfma.f32 s6, s4, s1\n"
        "vldr s15, [r2, #8]\n"
        "vfma.f32 s10, s8, s0\n"
        "vldr s16, [r3, #8]\n"
        "vfma.f32 s11, s9, s1\n"
        "vldr s20, [r2, #12]\n"
        "vfma.f32 s15, s13, s0\n"
        "vldr s21, [r3, #12]\n"
        "vfma.f32 s16, s14, s1\n"
        "vfma.f32 s20, s18, s0\n"
        "vstr s5, [r2, #0]\n"
        "vfma.f32 s21, s19, s1\n"
        "vstr s6, [r3, #0]\n"
        "vstr s10, [r2, #4]\n"
        "add.w r0, r0, #16\n"
        "vstr s11, [r3, #4]\n"
        "add.w r1, r1, #16\n"
        "vstr s15, [r2, #8]\n"
        "vstr s16, [r3, #8]\n"
        "vstr s20, [r2, #12]\n"
        "add.w r2, r2, #16\n"
        "vstr s21, [r3, #12]\n"
        "add.w r3, r3, #16\n"
        /* gen_gran end */
        "subs.w  r8, r8, #1\n"
        "bne.w   1b\n"
    "3:\n"                                    /* the last n % 4 */
        "ands    r9, r9, #3\n"
        "beq     5f\n"
    "4:\n"
        "lsl.w   r12, r5, #2\n"
        "vldr    s2, [r12]\n"
        "vldmia  r0!, {s3}\n"
        "vldmia  r1!, {s5}\n"
        "vldr    s4, [r2]\n"
        "vldr    s6, [r3]\n"
        "vmul.f32 s3, s3, s2\n"
        "vmul.f32 s5, s5, s2\n"
        "adds    r4, r4, r6\n"
        "adc.w   r5, r5, r7\n"
        "vfma.f32 s4, s3, s0\n"
        "vfma.f32 s6, s5, s1\n"
        "subs    r9, r9, #1\n"
        "vstmia  r2!, {s4}\n"
        "vstmia  r3!, {s6}\n"
        "bne     4b\n"
    "5:\n"
        "vpop    {d8-d10}\n"
        "pop     {r4-r9, sl, pc}\n");
}

/* FUN_080603ec for both channels at once: n frames (> 0) from the same phase, or fewer when the index reaches end (stock:
   index + 4 >= its limit); *at = the index, *phase = the phase, both as the two calls leave them. The index is where the
   left source has got to: compared as an address, worked out at the end. -> one past the last frame written to outl
   (resample_b2.c, the other caller, wants how many) */
__attribute__((naked)) float *rs2(const float *srcl __attribute__((unused)), const float *srcr __attribute__((unused)),
                                  float *outl __attribute__((unused)), float *outr __attribute__((unused)),
                                  float rate __attribute__((unused)), float ph __attribute__((unused)),
                                  int end __attribute__((unused)), int n __attribute__((unused)),
                                  int *at __attribute__((unused)), float *phase __attribute__((unused)))
{
    __asm__ volatile(
        "push    {r4-r8, lr}\n"
        "vpush   {d8-d9}\n"
        "ldrd    r5, r7, [sp, #40]\n"         /* end, n */
        "mov     r6, r0\n"
        "add.w   r5, r0, r5, lsl #2\n"        /* the left source at end */
        ".balign 8\n"
    "1:\n"                                    /* a new index: its four samples read */
        /* gen_gran rs2: tools/gen_gran.py writes these lines */
        "vldr s2, [r0, #8]\n"
        "vmul.f32 s12, s1, s1\n"
        "vldr s3, [r0, #12]\n"
        "vadd.f32 s17, s1, s0\n"
        "vldr s6, [r1, #8]\n"
        "vldr s7, [r1, #12]\n"
        "vsub.f32 s3, s3, s2\n"
        "vldr s4, [r0]\n"
        "vcvt.s32.f32 s18, s17\n"
        "vsub.f32 s7, s7, s6\n"
        "vldr s8, [r1]\n"
        "vsub.f32 s3, s3, s4\n"
        "vldr s5, [r0, #4]\n"
        "vldr s9, [r1, #4]\n"
        "vsub.f32 s2, s2, s4\n"
        "vsub.f32 s7, s7, s8\n"
        "vsub.f32 s10, s4, s5\n"
        "vadd.f32 s3, s3, s5\n"
        "vsub.f32 s11, s8, s9\n"
        "vadd.f32 s7, s7, s9\n"
        "vsub.f32 s10, s10, s3\n"
        "vmul.f32 s13, s3, s1\n"
        "vsub.f32 s11, s11, s7\n"
        "vmul.f32 s14, s7, s1\n"
        "vmul.f32 s15, s10, s12\n"
        "vmul.f32 s16, s11, s12\n"
        "vsub.f32 s6, s6, s8\n"
        "vfma.f32 s15, s12, s13\n"
        "vfma.f32 s16, s12, s14\n"
        "vmov r4, s18\n"
        "vcvt.f32.s32 s18, s18\n"
        "vfma.f32 s15, s2, s1\n"
        "add.w r0, r0, r4, lsl #2\n"
        "vfma.f32 s16, s6, s1\n"
        "add.w r1, r1, r4, lsl #2\n"
        "vsub.f32 s1, s17, s18\n"
        "vadd.f32 s15, s15, s5\n"
        "vadd.f32 s16, s16, s9\n"
        "vstr s15, [r2]\n"
        "add.w r2, r2, #4\n"
        "vstr s16, [r3]\n"
        "add.w r3, r3, #4\n"
        /* gen_gran end */
        "cbz     r4, 2f\n"                    /* r4: how far the index moved */
        "cmp     r0, r5\n"
        "bhs     3f\n"
        "subs    r7, #1\n"
        "bne.w   1b\n"
    "3:\n"
        "subs    r0, r0, r6\n"
        "ldrd    r5, r6, [sp, #48]\n"
        "asrs    r0, r0, #2\n"
        "str     r0, [r5]\n"
        "mov     r0, r2\n"
        "vstr    s1, [r6]\n"
        "vpop    {d8-d9}\n"
        "pop     {r4-r8, pc}\n"
        ".balign 8\n"                         /* here, not at 4: no filler in the way */
    "2:\n"
        "subs.w  r7, r7, #1\n"
        "beq.w   3b\n"
    "4:\n"                                    /* the same index: the same terms */
        /* gen_gran rs2_same: tools/gen_gran.py writes these lines */
        "vmul.f32 s12, s1, s1\n"
        "vmul.f32 s13, s3, s1\n"
        "vmul.f32 s14, s7, s1\n"
        "vmul.f32 s15, s10, s12\n"
        "vmul.f32 s16, s11, s12\n"
        "vadd.f32 s17, s1, s0\n"
        "vfma.f32 s15, s12, s13\n"
        "vfma.f32 s16, s12, s14\n"
        "vcvt.s32.f32 s18, s17\n"
        "vfma.f32 s15, s2, s1\n"
        "vfma.f32 s16, s6, s1\n"
        "vmov r4, s18\n"
        "vcvt.f32.s32 s18, s18\n"
        "vadd.f32 s15, s15, s5\n"
        "add.w r0, r0, r4, lsl #2\n"
        "vadd.f32 s16, s16, s9\n"
        "add.w r1, r1, r4, lsl #2\n"
        "vsub.f32 s1, s17, s18\n"
        "vstr s15, [r2]\n"
        "add.w r2, r2, #4\n"
        "vstr s16, [r3]\n"
        "add.w r3, r3, #4\n"
        /* gen_gran end */
        "cbnz    r4, 5f\n"
        "subs    r7, #1\n"
        "bne.w   4b\n"
        "b       3b\n"
    "5:\n"
        "cmp     r0, r5\n"
        "bhs     3b\n"
        "subs    r7, #1\n"
        "bne.w   1b\n"
        "b       3b\n");
}

/* stock's mix loop, instruction for instruction (0x08057ee2..0x08057f1c): at = 8192 * the place in the window */
__attribute__((naked, noinline)) static void mix_stock(const float *inl __attribute__((unused)),
                                                       const float *inr __attribute__((unused)),
                                                       float *outl __attribute__((unused)), float *outr __attribute__((unused)),
                                                       float gl __attribute__((unused)), float gr __attribute__((unused)),
                                                       int at __attribute__((unused)), int len __attribute__((unused)),
                                                       int n __attribute__((unused)))
{
    __asm__ volatile(
        "push    {r4-r7, lr}\n"
        "ldrd    r4, r7, [sp, #20]\n"
        "ldr     r6, [sp, #28]\n"
        "ldr     r5, =0x080d26ac\n"
    "1:\n"
        "vldmia  r0!, {s14}\n"
        "vldr    s15, [r2]\n"
        "sdiv    r12, r4, r7\n"
        "add.w   r12, r5, r12, lsl #2\n"
        "add.w   r4, r4, #0x2000\n"
        "vldr    s13, [r12]\n"
        "vmul.f32 s14, s14, s13\n"
        "vfma.f32 s15, s14, s0\n"
        "vstmia  r2!, {s15}\n"
        "vldmia  r1!, {s14}\n"
        "vldr    s15, [r3]\n"
        "vmul.f32 s14, s14, s13\n"
        "vfma.f32 s15, s14, s1\n"
        "vstmia  r3!, {s15}\n"
        "subs    r6, #1\n"
        "bne     1b\n"
        "pop     {r4-r7, pc}\n"
        ".ltorg\n");
}

/* a[na] and b[nb] (words) do not overlap */
static inline __attribute__((always_inline)) int apart(const void *a, int na, const void *b, int nb)
{
    return (uintptr_t)a + 4u * (uint32_t)na <= (uintptr_t)b || (uintptr_t)b + 4u * (uint32_t)nb <= (uintptr_t)a;
}

/* a rate of 1.0: the sample is read as it is (the bits: only 1.0 equals 1.0) */
static inline int at_root(const grain *g)
{
    uint32_t r;
    __builtin_memcpy(&r, &g->rate, 4);
    return r == 0x3F800000u;
}

/* stock's two calls: the left channel from a copy of the phase, the right one from the grain's own */
__attribute__((noinline)) static int rs_stock(float *const in[2], int need, float *const out[2], int n, grain *g)
{
    int at = 0, atl = 0;
    float ph = g->phase;
    resampler(in[0], need, &atl, &ph, out[0], n, g->rate);
    resampler(in[1], need, &at, &g->phase, out[1], n, g->rate);
    return at;
}

/* 2.12, grain.c: a grain of a pad with one of its grain settings modulated has a mark in the high bits of its length (0x20000000
   and up; a length itself is 48,720 at most): it is rendered, and followed by the next one, there. (weak: the rigs that build this
   file alone have none) */
/* frames(), read where it reads */
static inline __attribute__((always_inline)) int length(const void *buf)
{
    const int32_t *n = (const int32_t *)buf;
    return n[1] ? n[1] : n[0];
}
#define GR_MARK 0x20000000u
__attribute__((weak)) void gr_grain_b2(uint8_t *o, void *b, uint8_t *v, grain *g, void *tmp, void *rs, void *out);
#define USUAL 0x3FC00u     /* lengths below: the fast mix's proof holds (0x3FF00, below), one comparison */
static void sound(uint8_t *o, void *b, uint8_t *v, grain *g, void *tmp, void *rs, void *out);
static void sound_any(uint8_t *o, void *b, uint8_t *v, grain *g, void *tmp, void *rs, void *out);

/* o: the granular engine (+0x5bc: how deep it is in here), v: the voice, tmp / rs: stereo buffers for the samples read and
   for the resampled ones, out: the voice's */
__attribute__((naked)) void gran_grain_b2(uint8_t *o __attribute__((unused)), void *b __attribute__((unused)), uint8_t *v __attribute__((unused)),
                                          grain *g __attribute__((unused)), void *tmp __attribute__((unused)), void *rs __attribute__((unused)),
                                          void *out __attribute__((unused)))
{
    __asm__ volatile(
        "ldrb.w  ip, [r3]\n"
        "cmp.w   ip, #0\n"                   /* off */
        "beq.n   4f\n"
        "ldr.w   ip, [r3, #52]\n"            /* its length: a usual one? */
        "cmp.w   ip, %[most]\n"
        "bhs.n   5f\n"
        "ldr.w   ip, [r3, #40]\n"            /* it waits: .. */
        "cmp.w   ip, #0\n"
        "bgt.n   1f\n"
        "b.w     %[sound]\n"
    "1:\n"
        "str     r0, [sp, #-4]!\n"
        "ldr     r0, [sp, #12]\n"
        "ldr     r0, [r0, #4]\n"             /* .. a block's frames (stock's 0x0804d8e8) .. */
        "cbz     r0, 6f\n"
    "2:\n"
        "subs.w  ip, ip, r0\n"
        "ldr     r0, [sp], #4\n"
        "blt.n   3f\n"
        "str.w   ip, [r3, #40]\n"            /* .. or more */
    "4:\n"
        "bx      lr\n"
    "3:\n"
        "b.w     %[sound]\n"
    "5:\n"
        "cmp.w   ip, %[mark]\n"
        "bhs.n   7f\n"
        "b.w     %[any]\n"
    "7:\n"
        "b.w     %[own]\n"
    "6:\n"
        "ldr     r0, [sp, #12]\n"
        "ldr     r0, [r0]\n"
        "b       2b\n"
        :: [most] "I"(USUAL), [mark] "I"(GR_MARK), [sound] "i"(sound), [any] "i"(sound_any), [own] "i"(gr_grain_b2));
}

static inline __attribute__((always_inline)) void render(uint8_t *o, void *b, uint8_t *v, grain *g, void *tmp, void *rs, void *out, const int usual)
{
    int total = length(out), off = g->delay, n = total, need = total;
    if (off > 0) {
        if (off >= total) {
            g->delay = off - total;
            return;
        }
        g->delay = 0;
        n = total - off;
    } else
        off = 0;
    int *depth = (int *)(o + 0x5bc);
    const int d = *depth;
    if (d > 1)
        return;
    if (!at_root(g))
        need = (int)((uint32_t)(int)((float)n * g->rate) + 8u);
    int room = length(tmp);
    if (need >= room)
        need = room;
    float *in[2] = {0, 0};
    channels(tmp, &in[0], &in[1]);
    reader(*(void **)(v + 0xc), in[0], in[1], need, (int)g->pos);
    float *to[2];
    if (at_root(g))
        g->pos += need;
    else {
        to[0] = to[1] = 0;
        channels(rs, &to[0], &to[1]);
        int at = 0, read = (need > 0 ? need : 0) + 4;       /* the resampler reads in[0 .. read - 1] at most */
        float ph = g->phase, r = g->rate;
        /* a phase and a rate in range: the whole part taken every frame (stock: only from 1.0 up) is 0 below 1.0, and
           x - 0 is x; no NaN, no infinity, no step past what an int holds */
        if (n > 0 && r > 0.0f && r < 65536.0f && ph >= 0.0f && ph < 65536.0f && apart(to[0], n, in[0], read)
            && apart(to[0], n, in[1], read) && apart(to[1], n, in[0], read) && apart(to[1], n, in[1], read)
            && apart(to[0], n, to[1], n))
            rs2(in[0], in[1], to[0], to[1], r, ph, need - 4, n, &at, &g->phase);
        else
            at = rs_stock(in, need, to, n, g);
        g->pos += at;
        in[0] = to[0];
        in[1] = to[1];
    }
    to[0] = to[1] = 0;
    channels(out, &to[0], &to[1]);
    if (n >= g->left)
        n = g->left;
    volatile float gl = pan_left(g->pan);                   /* on the stack: no callee-saved register pushed for it */
    float gr = pan_right(g->pan);
    if (n > 0) {
        uint32_t w = (uint32_t)g->wpos, len = (uint32_t)g->wlen;
        float *ol = to[0] + off, *or_ = to[1] + off;
        if (w < 0x20000u && (uint32_t)n < 0x400u && (usual || len - 1u < 0x3FF00u) && apart(ol, n, or_, n) && apart(ol, n, in[0], n)
            && apart(ol, n, in[1], n) && apart(or_, n, in[0], n) && apart(or_, n, in[1], n)) {
            /* stock's entry for frame k is floor(8192 (w + k) / len). Here the first place 8192 w / len and the step
               8192 / len are taken in 1 / 2^28 of an entry, each rounded UP, 14 bits at a time (len <= 261,888: no
               product passes 32 bits). After k steps the sum is at most (k + 1) / 2^28 too high, the exact place is a
               multiple of 1 / len, and (k + 1) len < 2^10 * 2^18: the excess never reaches the next entry, so the
               floor is stock's for every frame (n < 1,024). The fraction is at most 1 - 1 / len, so rounding it up
               never carries out of its word */
            uint32_t a = w << 13, q = a / len, x = (a - q * len) << 14, h = x / len, l = ((x - h * len) << 14) + len - 1;
            uint32_t sq = 0x2000u / len, y = (0x2000u - sq * len) << 14, sh = y / len, sl = ((y - sh * len) << 14) + len - 1;
            mix4(in[0], in[1], ol, or_, gl, gr, (h << 18) + ((l / len) << 4), (WINDOW >> 2) + q,
                 (sh << 18) + ((sl / len) << 4), sq, n);
        } else
            mix_stock(in[0], in[1], ol, or_, gl, gr, (int)(w << 13), (int)len, n);
        g->wpos = (int)w + n;
    }
    g->left -= n;
    if (g->left <= 0) {                                     /* it ended in this block: the next one starts in it */
        *depth = d + 1;                                     /* (stock counts itself in for all of the above: nothing reads it there) */
        restart(o, b, v, 0, n, g);
        gran_grain_b2(o, b, v, g, tmp, rs, out);
        *depth = d;
    }
}
static __attribute__((noinline, used)) void sound(uint8_t *o, void *b, uint8_t *v, grain *g, void *tmp, void *rs, void *out)
{
    render(o, b, v, g, tmp, rs, out, 1);
}
static __attribute__((noinline, used)) void sound_any(uint8_t *o, void *b, uint8_t *v, grain *g, void *tmp, void *rs, void *out)
{
    render(o, b, v, g, tmp, rs, out, 0);
}
