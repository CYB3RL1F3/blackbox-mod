/*
 * A pad's own FILTER and DELAY: the sound (2.9). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, audio task.
 *
 * WHERE. ins_render (insert_dsp.c), after the pad's insert, on the pad's own stereo mix; Saturation, the four sends and the
 * output bus follow. One 12 dB trapezoidal state-variable filter, in one of two places, and stock's FX delay in the pad itself:
 *   Filter On     dry = F(dry), out = dry + w,   w = line(t - time),      line in = send dry + feedback w
 *   Filter Delay  out = dry + w,                 w = F(line(t - time)),   the same: filtered once more each time round
 * As stock's (process 0x080548c8): the send's law is 10^(2 (x - 1)), the feedback is linear up to 100 %, there is nothing else
 * in the loop, and a new time GLIDES: the read point runs at half to twice the speed until it is there (0x0806ab70), so the
 * repeats bend in pitch like a tape's. Send at 0: no new sound goes in, the line rings out. The time is a note's length at the
 * tempo, or since 2.10 one of its own in ms (time_of): 5 ms at least, less than stock's 5.3. While something moves that one the
 * read point stops between two frames (1/128), so a slow LFO on it has no steps.
 * PING-PONG, stock's too: the left goes into the left and is heard 1, 3, 5 .. times the time later, the right into the right and
 * 2, 4, 6 .. later; Feedback counts once every two. One line does it, twice as long: the left is heard at 1 x the time, the
 * right at 2 x, and what is 2 x old goes back in on both sides. So the switch only moves a read point, and that glides.
 * THE LINE is pdmem.c's: a 128-frame block is written in one piece, read in one or two, and a silent one is not kept. Its
 * samples are 16 bits with a scale per block (4 bits), so the rounding is 90 dB under what sounds, loud or soft, and nothing
 * clips below +30 dBFS: stock's line is 32-bit float, at twice the memory.
 * A PAD WITH NEITHER runs none of this: its sound is 2.8's, bit for bit.
 */
#include <stdint.h>
#include "insert/insert.h"
#include "core/j3.h"
#include "modulation/lfo.h"
#include "padfx/padfx.h"
#include "padfx/pdmem.h"

#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")

#define FS      48000.0f
#define N       128                          /* the audio block (PD_BLOCK) */
#define BANK2 __attribute__((noinline))
typedef uint32_t __attribute__((may_alias)) word_t;
#define REST  22500u                         /* blocks (60 s) without a new sound after which stock's delay rests (0x002bf200
                                                frames): 15 repeats at its longest time. Ours holds 15 at any (rest_of) */
#define FADE_LOG 9                           /* it then goes down to nothing in 2^9 blocks (1.4 s) and gives its memory back */

/* a pad's values, as they are this block */
#define SYNC_FREE 0xffu
struct pfx_in {
    float cutoff, res, fb, send, bpm;        /* 0..1: 20 Hz x 2^(10 x), stock's Res curve, ..; the tempo, or Time (0..1) */
    unsigned mode, filt, sync, ping;         /* sync: its place in the list, or SYNC_FREE */
};

static inline float maxf(float a, float b) { __asm__("vmaxnm.f32 %0, %1, %2" : "=t"(a) : "t"(a), "t"(b)); return a; }
static inline float minf(float a, float b) { __asm__("vminnm.f32 %0, %1, %2" : "=t"(a) : "t"(a), "t"(b)); return a; }
static inline float sqrt_f(float a) { __asm__("vsqrt.f32 %0, %1" : "=t"(a) : "t"(a)); return a; }
static float exp2_f(float x)                 /* x >= 0 */
{
    int i = (int)x;
    float f = x - (float)i, p = 1.0f + f * (0.693032f + f * (0.2413803f + f * (0.0520315f + f * 0.0135562f)));
    union { uint32_t u; float f; } v = {(uint32_t)(i + 127) << 23};
    return v.f * p;
}

static float tan_approx(float x)             /* filter_dsp.c's */
{
    float x2 = x * x;
    return x * (15.0f - x2) / (15.0f - 6.0f * x2);
}

/* ---- the filter ---- */
/*
 * The trapezoidal state-variable filter (Zavalishin / Gillet, one stage: 12 dB an octave) with its loop solved ahead of the
 * samples: with h = 1 / (1 + g (r + g)), t = x - s2:
 *     out = D t + C s1 + M s2,   s1 += a s1 + b t,   s2 += b s1 + c t
 *     b = 2 g h,  a = -b (r + g),  c = b g,  D = h (hp + bp g + lp g g),  C = h (bp + lp g - hp (r + g)),  M = lp
 * for any mix hp / bp / lp: 8 operations a channel, any mode, and the state waits 2 of them, not 6. s1^2 + s2^2 never
 * grows with x = 0 for any g, r >= 0, so neither does it for any point between two settings: the six numbers can move
 * in a straight line from one block's to the next's, whatever moves (Cutoff, Res, the mode), and it stays stable.
 */
enum { KA, KB, KC, KD, KS, KM };

/* the peak's level: the band-pass and the notch peak at 1; a low- or high-pass over the default Res gives back half of its
   peak's dB (18.1 x at Res 100 % would be +25 dB: here -11 dB under it and +14 dB on it) */
static void pfx_coef(struct pfx_state *t, const struct pfx_in *in)
{
    float hz = 20.0f * exp2_f(10.0f * in->cutoff);
    hz = hz > 0.45f * FS ? 0.45f * FS : hz;
    const float g = tan_approx(3.14159265f / FS * hz), r = 10.0f / exp2_f(7.5f * in->res);   /* 1 / Q: stock's Res, 0.1 .. 18.1 */
    const float h = 1.0f / (1.0f + g * (r + g)), b = 2.0f * g * h;
    float lv = 1.0f, hp = 0.0f, bp = 0.0f, lp = 0.0f;
    float *k = t->k_to;
    t->comp = 1.0f;
    if (in->mode == PFX_LP || in->mode == PFX_HP) {
        if (r < 0.7433f)
            lv = sqrt_f(1.3454f * r);
        if (r < 1.4142135f)                                  /* 1 / its peak: the loop's gain stays under Feedback */
            t->comp = r * sqrt_f(1.0f - 0.25f * r * r) / lv;
    }
    if (in->mode == PFX_BP)
        bp = r;
    else {
        hp = in->mode == PFX_LP ? 0.0f : lv;
        lp = in->mode == PFX_HP ? 0.0f : lv;
    }
    const float m[3] = {hp, bp, lp};
    if (t->mstep) {                                          /* a new mode: there in 4 blocks (11 ms), on an S-curve */
        const float u = 0.25f * (float)(4u - --t->mstep), v = u * u * (3.0f - 2.0f * u);
        for (int j = 0; j < 3; j++)
            t->mix[j] = t->mix0[j] + v * (m[j] - t->mix0[j]);
    } else
        for (int j = 0; j < 3; j++)
            t->mix[j] = m[j];
    hp = t->mix[0], bp = t->mix[1], lp = t->mix[2];
    k[KA] = -b * (r + g);
    k[KB] = b;
    k[KC] = b * g;
    k[KD] = h * (hp + bp * g + lp * g * g);
    k[KS] = h * (bp + lp * g - hp * (r + g));
    k[KM] = lp;
}

#define SVF(x, s1, s2, y)                                                                                               \
    do {                                                                                                                \
        const float t_ = (x) - s2;                                                                                      \
        y = kd * t_ + ks * s1 + km * s2;                                                                                \
        s2 = s2 + kb * s1 + kc * t_;                                                                                    \
        s1 = s1 + ka * s1 + kb * t_;                                                                                    \
    } while (0)

/* PD_BLOCK frames in place through the filter whose state is s; move: the coefficients go to k_to over them */
static inline __attribute__((always_inline)) void filt_loop(const struct pfx_state *t, float *s, float *l, float *r, const int st,
                                                            const int move)
{
    float ka = t->k[KA], kb = t->k[KB], kc = t->k[KC], kd = t->k[KD], ks = t->k[KS], km = t->k[KM], v[6] = {0};
    float a1 = s[0], a2 = s[1], b1 = s[2], b2 = s[3];
    if (move)
        for (int j = 0; j < 6; j++)
            v[j] = (t->k_to[j] - t->k[j]) * (1.0f / N);
    const float *e = l + N;
    do {
        if (move)
            ka += v[KA], kb += v[KB], kc += v[KC], kd += v[KD], ks += v[KS], km += v[KM];
        float x = *l, y = st ? *r : 0.0f;
        SVF(x, a1, a2, x);
        if (st)
            SVF(y, b1, b2, y);
        *l++ = x;
        if (st)
            *r++ = y;
    } while (l != e);
    s[0] = a1, s[1] = a2, s[2] = b1, s[3] = b2;
}

static void settle(struct pfx_state *t)
{
    for (int j = 0; j < 6; j++)
        t->k[j] = t->k_to[j];
    t->moves = 0;
}

/*
 * THE FILTER'S LOOPS as scheduled asm (2.11, tools/gen_padfx.py): two frames a turn (one channel alone: four), the C loops' float operations on
 * the same operands in each value's own order, so the same bits (test_padfx_kern.py). A frame in the cycle model, two channels / one:
 *   the filter alone 24 -> 18.5 / 16 -> 11.5; with the delay: On 56 -> 32.5 / 32 -> 18, In the delay 62 -> 32 / 34 -> 21;
 *   Ping-Pong: On 58 -> 35 / 34 -> 21.5, In the delay 78 -> 44 / 51 -> 29; on the move three to six more.
 * The C still runs what they do not take: a line whose two pieces meet at an odd frame; a time that glides; a move of Send, of Feedback, or
 * of the low-pass's gain (another Mode, Res in its upper part). Cutoff's moves, an LFO's, are theirs.
 */
#include "padfx/padfx_kern.inc"
static inline __attribute__((always_inline)) void put(float *p, const float *q, int n)
{
    for (int i = 0; i < n; i++)
        ((word_t *)p)[i] = ((const word_t *)q)[i];
}
static inline __attribute__((always_inline)) void steps(const struct pfx_state *t, float *p)
{
    for (int j = KA; j <= KS; j++)
        p[j] = (t->k_to[j] - t->k[j]) * (1.0f / N);
}
static BANK2 void filt_c(const struct pfx_state *t, float *s, float *l, float *r);
static BANK2 void filt(const struct pfx_state *t, float *s, float *l, float *r)
{
    float p[16];
    const int mv = t->moves, w = r ? 4 : 2;
    if (mv && t->k_to[KM] != t->k[KM]) {
        filt_c(t, s, l, r);
        return;
    }
    put(p, t->k, 6);
    put(p + 6, s, w);
    if (mv)
        steps(t, p + 6 + w);
    (mv ? r ? filt_sv : filt_mv : r ? filt_s : filt_m)(l, r, 0, 0, 0, N, p);
    put(s, p + 6, w);
}

static BANK2 void filt_c(const struct pfx_state *t, float *s, float *l, float *r)
{
    if (t->moves) {
        if (r)
            filt_loop(t, s, l, r, 1, 1);
        else
            filt_loop(t, s, l, 0, 0, 1);
    } else if (r)
        filt_loop(t, s, l, r, 1, 0);
    else
        filt_loop(t, s, l, 0, 0, 0);
}

/* the block a filter comes in or goes out: from its input to its output (in) or back, on an S-curve. x: 2 x N of room */
static BANK2 void filt_x(const struct pfx_state *t, float *s, float *l, float *r, int in, float *x)
{
    float *y = x + N;
    if (in) {                                                /* at rest on its input's level (low-pass, notch) */
        const float o = t->mode == PFX_LP || t->mode == PFX_NOTCH ? 1.0f : 0.0f;
        s[0] = s[2] = 0.0f;
        s[1] = o * l[0];
        s[3] = o * r[0];
    }
    for (int i = 0; i < N; i++) {
        x[i] = l[i];
        y[i] = r[i];
    }
    filt(t, s, x, y);
    float u = in ? 0.0f : 1.0f;
    const float du = in ? 1.0f / N : -1.0f / N;
    for (int i = 0; i < N; i++) {
        u += du;
        const float v = u * u * (3.0f - 2.0f * u);
        l[i] += v * (x[i] - l[i]);
        r[i] += v * (y[i] - r[i]);
    }
}

/* ---- the line ---- */
/*
 * What goes in is worked out in 1 / 2^26 (+-32), its largest bits or-ed; the block is then kept at the scale they ask for:
 * scale e (1..15) = a shift of e + 1, so its full scale is 2^(e - 10). Under -90 dBFS it is silence (0), and is not kept.
 */
#define QB 26
#define SILENT_BITS (QB - 15)

static inline int32_t to_q26(float f) { int32_t v; __asm__("vcvt.s32.f32 %1, %1, #26\n\tvmov %0, %1" : "=r"(v), "+t"(f)); return v; }

static inline float scale_of(unsigned e)     /* a kept sample's worth: 2^(e + 1 - 26), and what KEEP took off */
{
    union { uint32_t u; float f; } v = {e ? ((e + 1u - QB + 127u) << 23) | 0x100u : 0u};   /* (silent: 0, whatever is read) */
    return v.f;
}

static inline unsigned scale_for(uint32_t acc)
{
    int nb = 32 - __builtin_clz(acc | 1u);
    return nb <= SILENT_BITS ? 0u : nb < 17 ? 1u : (unsigned)(nb - 16);
}

/* the block kept: rounded to nearest, two samples a word. k = 2^(32 - shift) (1 - 2^-15): the largest one stays under 2^15 */
static BANK2 void keep(int16_t *o, const int32_t *x, unsigned e, int st)
{
    const int32_t k = (int32_t)((1u << (31u - e)) - (1u << (16u - e)));
    const int16_t *end = o + 2 * N;
    if (st)
        __asm__ volatile("1: ldmia %1!, {r3, r4, r5, r6, r8, r9, r10, r11}\n\t"
                         "smmulr r3, r3, %3\n\tsmmulr r4, r4, %3\n\tsmmulr r5, r5, %3\n\tsmmulr r6, r6, %3\n\t"
                         "smmulr r8, r8, %3\n\tsmmulr r9, r9, %3\n\tsmmulr r10, r10, %3\n\tsmmulr r11, r11, %3\n\t"
                         "pkhbt r3, r3, r4, lsl #16\n\tpkhbt r4, r5, r6, lsl #16\n\t"
                         "pkhbt r5, r8, r9, lsl #16\n\tpkhbt r6, r10, r11, lsl #16\n\t"
                         "stmia %0!, {r3, r4, r5, r6}\n\tcmp %0, %2\n\tbne 1b"
                         : "+r"(o), "+r"(x) : "r"(end), "r"(k) : "r3", "r4", "r5", "r6", "r8", "r9", "r10", "r11", "cc", "memory");
    else
        __asm__ volatile("1: ldmia %1!, {r3, r4, r5, r6}\n\t"
                         "smmulr r3, r3, %3\n\tsmmulr r4, r4, %3\n\tsmmulr r5, r5, %3\n\tsmmulr r6, r6, %3\n\t"
                         "pkhbt r3, r3, r3, lsl #16\n\tpkhbt r4, r4, r4, lsl #16\n\t"
                         "pkhbt r5, r5, r5, lsl #16\n\tpkhbt r6, r6, r6, lsl #16\n\t"
                         "stmia %0!, {r3, r4, r5, r6}\n\tcmp %0, %2\n\tbne 1b"
                         : "+r"(o), "+r"(x) : "r"(end), "r"(k) : "r3", "r4", "r5", "r6", "cc", "memory");
}

/* what a block hears of the line: na frames at p[0], the rest at p[1], each with its scale. Gliding: frames in a row at p[0], the
   read point starts ph / 2^14 after the first and goes inc / 2^14 further each time */
struct span { const int16_t *p[2]; unsigned na; float sc[2]; uint32_t inc, ph; };
/* a read point and a time are in 1/128 frames; whole ones, but for a Time something moves (time_of) */
#define GB 7
#define FRAMES(g) (((g) + (1u << GB) - 1u) >> GB)            /* the frames that are needed for it */

static void span_at(struct pd_pool *p, unsigned q, uint32_t d, struct span *s, uint16_t *cur)
{
    const unsigned e = pd_read(p, q, d, &s->p[0], &s->na, &s->p[1], cur);
    s->sc[0] = scale_of(e & 15u);
    s->sc[1] = scale_of(e >> 8);
}

/*
 * The block while the read point glides, stock's arithmetic (0x0806ab70) in whole numbers: the speed is
 * (gap - time + 128) / 128 between 1/2 and 2 for the block, a straight line between two frames; 128 steps of that are a whole
 * number of 1/128 frames, so each block starts on one (a whole frame, at speed 1: a plain copy). The frames it needs (257 at
 * most) have to be in a row at one scale: they are, or are copied to buf. The last one is behind the write point for any time
 * over 129 frames: it is at 128 - the speed - where the point is after the block, and that one is never nearer than the time.
 */
#define PB 14
static BANK2 uint32_t span_glide(struct pd_pool *p, unsigned q, uint32_t gap, uint32_t to, struct span *s, word_t *buf, uint16_t *cur)
{
    uint16_t at = cur ? *cur : PD_NONE;
    int32_t v = (int32_t)(gap - to) + (1 << PB);              /* (128 x 1/128 frames a block is 2^14 a frame) */
    v = v < 1 << (PB - 1) ? 1 << (PB - 1) : v > 2 << PB ? 2 << PB : v;
    s->inc = (uint32_t)v;
    s->ph = ((0u - gap) & ((1u << GB) - 1u)) << (PB - GB);
    unsigned left = ((s->ph + (N - 1) * s->inc) >> PB) + 2u, k = 0, top = 0, row = 1;
    struct { const int16_t *p; unsigned n, e; } c[7];
    for (uint32_t d = FRAMES(gap); left; d -= N) {
        unsigned na, e = pd_read(p, q, d, &c[k].p, &na, &c[k + 1].p, &at);
        if (cur && !k)
            *cur = at;
        for (unsigned j = 0; j < 2 && left; j++, e >>= 8, na = N - na) {
            const unsigned n = na < left ? na : left;
            if (!n)
                break;
            c[k].n = n;
            c[k].e = e & 15u;
            top = c[k].e > top ? c[k].e : top;
            row &= k == 0 || (c[k].e == c[0].e && c[k].p == c[k - 1].p + 2u * c[k - 1].n);
            left -= n;
            k++;
        }
    }
    s->p[0] = c[0].p;
    s->sc[0] = scale_of(top) * (1.0f / (1 << PB));
    if (!row) {
        s->p[0] = (const int16_t *)buf;
        for (unsigned i = 0; i < k; i++) {
            const word_t *a = (const word_t *)c[i].p;
            const unsigned by = top - c[i].e;
            if (!by)
                for (unsigned n = c[i].n; n; n--)
                    *buf++ = *a++;
            else
                for (unsigned n = c[i].n; n; n--, a++)
                    *buf++ = c[i].e ? (((uint32_t)((int32_t)*a >> by)) & 0xffff0000u) | (uint16_t)((int16_t)*a >> by) : 0u;
        }
    }
    return gap - (uint32_t)(v - (1 << PB));                  /* where it is after the block */
}
static inline int32_t smuad(uint32_t a, uint32_t b) { int32_t v; __asm__("smuad %0, %1, %2" : "=r"(v) : "r"(a), "r"(b)); return v; }
/* the two frames at ph, weighed: a is frame 0 (L low, R high), b frame 1, w = 1 - f | f << 16 */
#define PAIR_L(a, b) (((a) & 0xffffu) | (b) << 16)
#define PAIR_R(a, b) (((b) & 0xffff0000u) | (a) >> 16)

/* the time (t->d). A note's length at the tempo: as stock's (0x080547e4: an even number of frames, 256 at least), with no
   maximum (stock's lines end at 4 s). In ms (padfx.h pf_ms): even too, 240 at least; but while something moves it, wherever
   that is between two frames, and in the block after its last move on the nearest even one */
static void time_of(struct pfx_state *t, const struct pfx_in *in)
{
    /* padfx.c's sync_names in 1/64 notes, 1/16 of a beat */
    static const float len[17] = {1.0f, 2.0f, 4.0f, 16.0f / 3.0f, 6.0f, 8.0f, 32.0f / 3.0f, 12.0f, 16.0f, 64.0f / 3.0f, 24.0f,
                                  32.0f, 48.0f, 64.0f, 128.0f, 256.0f, 512.0f};
    if (in->sync == t->sync_for && in->bpm == t->bpm_for) {
        if (in->sync == SYNC_FREE)
            t->d = (t->d + (1u << GB)) & ~((2u << GB) - 1u);
        return;
    }
    t->sync_for = in->sync;
    t->bpm_for = in->bpm;
    if (in->sync == SYNC_FREE) {
        float x = in->bpm * (float)TIME_TOP;
        const float at = (float)(int)(x + 0.5f), off = x - at;
        if (off < 1.0f / 4096.0f && off > -1.0f / 4096.0f)
            x = at;                                          /* (one of the list's: its time exactly) */
        t->d = (uint32_t)(pf_ms(x) * (FS / 1000.0f * (1 << GB)));
        return;
    }
    const float bpm = in->bpm > 20.0f ? in->bpm : 120.0f;
    const uint32_t d = (uint32_t)minf(len[in->sync] * (60.0f / 16.0f * FS) / bpm + 0.5f, 8.0e6f) & ~1u;
    t->d = (d < 2u * N ? 2u * N : d) << GB;
}

static uint32_t rest_of(uint32_t loop) { const uint32_t r = loop * 15u / N; return r > REST ? r : REST; }

/* stock's send law (FX1 / FX2 of a pad): 0 is none, then -40 dB to 0 dB */
static float send_of(struct pfx_state *t, float send)
{
    if (send != t->send_for) {
        t->send_for = send;
        t->send_to = send > 0.0f ? 0.01f * exp2_f(6.6438562f * minf(send, 1.0f)) : 0.0f;
    }
    return t->send_to;
}

static BANK2 void span_floats(const struct span *s, int gl, float *l, float *r)
{
    const word_t *a = (const word_t *)s->p[0];
    uint32_t ph = gl ? s->ph : 0u;
    for (unsigned i = 0; i < N; i++, ph += s->inc)
        if (gl) {
            const uint32_t a0 = a[ph >> PB], a1 = a[(ph >> PB) + 1u], w = (ph & ((1u << PB) - 1u)) * 0xffffu + (1u << PB);
            l[i] = (float)smuad(PAIR_L(a0, a1), w) * s->sc[0];
            r[i] = (float)smuad(PAIR_R(a0, a1), w) * s->sc[0];
        } else {
            const int j = i >= s->na;
            const int16_t *k = s->p[j] + 2u * (j ? i - s->na : i);
            l[i] = (float)k[0] * s->sc[j];
            r[i] = (float)k[1] * s->sc[j];
        }
}

/* the block when something is on its way (a filter coming in or out, a fade): the repeats are at wl, wr, the left that
   is fed back at wf (wl, but with Ping-Pong). go: their level at the block's start and end */
static BANK2 uint32_t line_mix(float *l, float *r, const float *wl, const float *wr, const float *wf, int32_t *o, const float *g0,
                               const float *g1)
{
    float gs = g0[0], gf = g0[1], go = g0[2];
    const float ds = (g1[0] - gs) * (1.0f / N), df = (g1[1] - gf) * (1.0f / N), dg = (g1[2] - go) * (1.0f / N);
    uint32_t acc = 0;
    for (const float *e = wl + N; wl != e; wl++, wr++, wf++, l++, r++, o += 2) {
        const float x = *l, y = *r;
        gs += ds, gf += df, go += dg;
        const int32_t u = to_q26(x * gs + *wf * gf), v = to_q26(y * gs + *wr * gf);
        o[0] = u;
        o[1] = v;
        acc |= (uint32_t)(u ^ (u >> 31)) | (uint32_t)(v ^ (v >> 31));
        *l = x + *wl * go;
        *r = y + *wr * go;
    }
    return acc;
}

/* The usual block: one loop does it all. fl: where the filter is (PFX_*). st: two channels, else what is written is the left
   twice. move: the gains go to gs, gf and the filter's coefficients to k_to */
static inline __attribute__((always_inline)) uint32_t fuse(struct pfx_state *t, float *l, float *r, const struct span *s, int32_t *o,
                                                           float gs, float gf, const int fl, const int st, const int move,
                                                           const int gl)
{
    float ka = t->k[KA], kb = t->k[KB], kc = t->k[KC], kd = t->k[KD], ks = t->k[KS], km = t->k[KM], v[6] = {0};
    float *z = fl == FILT_ON ? t->z : t->s, a1 = z[0], a2 = z[1], b1 = z[2], b2 = z[3], ds = 0.0f, df = 0.0f;
    if (move) {
        for (int j = 0; j < 6 && fl; j++)
            v[j] = (t->k_to[j] - t->k[j]) * (1.0f / N);
        ds = (gs - t->gs) * (1.0f / N), df = (gf - t->gf) * (1.0f / N);
        gs = t->gs, gf = t->gf;
    }
    uint32_t acc = 0;
    const int16_t *a = s->p[0];
    unsigned c = s->na;
    uint32_t ph = gl ? s->ph : 0u;
    const uint32_t inc = s->inc;
    for (int j = 0; j < (gl ? 1 : 2); j++, a = s->p[1], c = N - c) {
        const float sc = s->sc[j];
        for (const float *e = l + (gl ? N : c); l != e;) {
            int32_t v0, v1 = 0;
            if (gl) {
                const word_t *at = (const word_t *)a + (ph >> PB);
                const uint32_t a0 = at[0], a1 = at[1], f = ph & ((1u << PB) - 1u), w = f * 0xffffu + (1u << PB);
                v0 = smuad(PAIR_L(a0, a1), w);
                if (st)
                    v1 = smuad(PAIR_R(a0, a1), w);
                ph += inc;
            } else {
                v0 = a[0];
                if (st)
                    v1 = a[1];
                a += 2;
            }
            float x = (float)v0 * sc, y = st ? (float)v1 * sc : 0.0f, dl = *l, dr = st ? *r : 0.0f;
            if (move) {
                if (fl)
                    ka += v[KA], kb += v[KB], kc += v[KC], kd += v[KD], ks += v[KS], km += v[KM];
                gs += ds, gf += df;
            }
            if (fl == FILT_ON) {
                SVF(dl, a1, a2, dl);
                if (st)
                    SVF(dr, b1, b2, dr);
            }
            if (fl == FILT_DELAY) {
                SVF(x, a1, a2, x);
                if (st)
                    SVF(y, b1, b2, y);
            }
            *l++ = dl + x;
            if (st)
                *r++ = dr + y;
            const int32_t u = to_q26(dl * gs + x * gf);
            *o++ = u;
            acc |= (uint32_t)(u ^ (u >> 31));
            if (st) {
                const int32_t w = to_q26(dr * gs + y * gf);
                *o++ = w;
                acc |= (uint32_t)(w ^ (w >> 31));
            }
        }
    }
    if (fl)
        z[0] = a1, z[1] = a2, z[2] = b1, z[3] = b2;
    return acc;
}
typedef uint32_t (*fuse_fn)(struct pfx_state *t, float *l, float *r, const struct span *s, int32_t *o, float gs, float gf);
#define FUSE(name, fl, st, mv)                                                                                          \
    static __attribute__((noipa)) uint32_t name(struct pfx_state *t, float *l, float *r, const struct span *s, int32_t *o, float gs, float gf) \
    { return fuse(t, l, r, s, o, gs, gf, fl, st, (mv) != 0, (mv) == 2); }
#define FUSE4(name, fl) FUSE(name##mv, fl, 0, 1) FUSE(name##sv, fl, 1, 1) FUSE(name##mg, fl, 0, 2) FUSE(name##sg, fl, 1, 2)
#define FUSE6(name, fl) FUSE(name##m, fl, 0, 0) FUSE(name##s, fl, 1, 0) FUSE4(name, fl)
#define PLAIN(name, run, w)                                                                                             \
    static uint32_t name(struct pfx_state *t __attribute__((unused)), float *l, float *r, const struct span *s, int32_t *o, float gs, \
                         float gf)                                                                                      \
    {                                                                                                                   \
        const unsigned c = s->na;                                                                                       \
        const uint32_t acc = run(l, r, s->p[0], o, c, gs, gf, s->sc[0]);                                                \
        return c == N ? acc : acc | run(l + c, r + c, s->p[1], o + (w) * c, N - c, gs, gf, s->sc[1]);                   \
    }
/*
 * The two loops with the filter off and nothing on its way, the usual delay, as scheduled asm (2.10): fuse's and ping's
 * float operations on the same operands, in each value's own order, and only what is independent interleaved: the same bits.
 * The bodies are tools/gen_gran.py's. In the cycle model, a frame: two channels 41 -> 16, one 24 -> 8; Ping-Pong 44 -> 17,
 * 26 -> 12. -> the or of what goes into the line (o), as scale_for wants it. Proof: test_padfx_loop.py.
 */
_Static_assert(__builtin_offsetof(struct pd_pool, zero) % 4u == 0u, "a frame of the line is read as a word (vldr)");
__attribute__((naked, noinline)) static uint32_t line_s(float *l __attribute__((unused)), float *r __attribute__((unused)), const int16_t *a __attribute__((unused)),
                                                        int32_t *o __attribute__((unused)), unsigned n __attribute__((unused)), float gs __attribute__((unused)),
                                                        float gf __attribute__((unused)), float sc __attribute__((unused)))
{
    __asm__ volatile(
        "push    {r4-r11, lr}\n"
        "vpush   {d8-d13}\n"
        "ldr     r12, [sp, #84]\n"          /* n */
        "movs    r5, #0\n"
        "bics    r4, r12, #3\n"
        "beq     2f\n"
        "add.w   r4, r0, r4, lsl #2\n"
        ".balign 8\n"
    "1:\n"
        /* gen_gran line_s4: tools/gen_gran.py writes these lines */
        "ldrsh.w r7, [r2, #2]\n"
        "vldr s4, [r2, #0]\n"
        "vmov s5, r7\n"
        "ldrsh.w r9, [r2, #6]\n"
        "vcvt.f32.s16 s4, s4, #0\n"
        "vldr s10, [r2, #4]\n"
        "vcvt.f32.s32 s5, s5\n"
        "vldr s8, [r0, #0]\n"
        "vmov s11, r9\n"
        "vldr s9, [r1, #0]\n"
        "vmul.f32 s4, s4, s2\n"
        "ldrsh.w r11, [r2, #10]\n"
        "vmul.f32 s5, s5, s2\n"
        "vldr s16, [r2, #8]\n"
        "vcvt.f32.s16 s10, s10, #0\n"
        "vldr s14, [r0, #4]\n"
        "vmul.f32 s6, s4, s1\n"
        "vldr s15, [r1, #4]\n"
        "vmul.f32 s7, s5, s1\n"
        "ldrsh.w lr, [r2, #14]\n"
        "vcvt.f32.s32 s11, s11\n"
        "vldr s22, [r2, #12]\n"
        "vfma.f32 s6, s8, s0\n"
        "vldr s20, [r0, #8]\n"
        "vfma.f32 s7, s9, s0\n"
        "vldr s21, [r1, #8]\n"
        "vmul.f32 s10, s10, s2\n"
        "vldr s26, [r0, #12]\n"
        "vmul.f32 s11, s11, s2\n"
        "vldr s27, [r1, #12]\n"
        "vmov s17, r11\n"
        "add.w r2, r2, #16\n"
        "vmul.f32 s12, s10, s1\n"
        "vmul.f32 s13, s11, s1\n"
        "vcvt.s32.f32 s6, s6, #26\n"
        "vcvt.f32.s16 s16, s16, #0\n"
        "vcvt.s32.f32 s7, s7, #26\n"
        "vcvt.f32.s32 s17, s17\n"
        "vfma.f32 s12, s14, s0\n"
        "vfma.f32 s13, s15, s0\n"
        "vmov r6, r7, s6, s7\n"
        "vmul.f32 s16, s16, s2\n"
        "vmul.f32 s17, s17, s2\n"
        "strd r6, r7, [r3, #0]\n"
        "vmov s23, lr\n"
        "eor.w r6, r6, r6, asr #31\n"
        "vmul.f32 s18, s16, s1\n"
        "orr.w r5, r5, r6\n"
        "vmul.f32 s19, s17, s1\n"
        "eor.w r7, r7, r7, asr #31\n"
        "vcvt.s32.f32 s12, s12, #26\n"
        "orr.w r5, r5, r7\n"
        "vcvt.f32.s16 s22, s22, #0\n"
        "vcvt.s32.f32 s13, s13, #26\n"
        "vcvt.f32.s32 s23, s23\n"
        "vadd.f32 s4, s4, s8\n"
        "vadd.f32 s5, s5, s9\n"
        "vfma.f32 s18, s20, s0\n"
        "vfma.f32 s19, s21, s0\n"
        "vstr s4, [r0, #0]\n"
        "vmov r8, r9, s12, s13\n"
        "vstr s5, [r1, #0]\n"
        "vmul.f32 s22, s22, s2\n"
        "vmul.f32 s23, s23, s2\n"
        "strd r8, r9, [r3, #8]\n"
        "vadd.f32 s10, s10, s14\n"
        "eor.w r8, r8, r8, asr #31\n"
        "vadd.f32 s11, s11, s15\n"
        "orr.w r5, r5, r8\n"
        "vmul.f32 s24, s22, s1\n"
        "eor.w r9, r9, r9, asr #31\n"
        "vmul.f32 s25, s23, s1\n"
        "vstr s10, [r0, #4]\n"
        "vcvt.s32.f32 s18, s18, #26\n"
        "vstr s11, [r1, #4]\n"
        "vcvt.s32.f32 s19, s19, #26\n"
        "orr.w r5, r5, r9\n"
        "vfma.f32 s24, s26, s0\n"
        "vfma.f32 s25, s27, s0\n"
        "vmov r10, r11, s18, s19\n"
        "vadd.f32 s16, s16, s20\n"
        "vadd.f32 s17, s17, s21\n"
        "strd r10, r11, [r3, #16]\n"
        "eor.w r10, r10, r10, asr #31\n"
        "vcvt.s32.f32 s24, s24, #26\n"
        "vstr s16, [r0, #8]\n"
        "vcvt.s32.f32 s25, s25, #26\n"
        "vstr s17, [r1, #8]\n"
        "orr.w r5, r5, r10\n"
        "eor.w r11, r11, r11, asr #31\n"
        "vadd.f32 s22, s22, s26\n"
        "orr.w r5, r5, r11\n"
        "vadd.f32 s23, s23, s27\n"
        "vmov r12, lr, s24, s25\n"
        "vstr s22, [r0, #12]\n"
        "add.w r0, r0, #16\n"
        "strd r12, lr, [r3, #24]\n"
        "eor.w r12, r12, r12, asr #31\n"
        "vstr s23, [r1, #12]\n"
        "orr.w r5, r5, r12\n"
        "eor.w lr, lr, lr, asr #31\n"
        "add.w r1, r1, #16\n"
        "orr.w r5, r5, lr\n"
        "add.w r3, r3, #32\n"
        /* gen_gran end */
        "cmp.w   r0, r4\n"
        "bne.w   1b\n"
    "2:\n"                                    /* the last n % 4 */
        "ldr     r4, [sp, #84]\n"
        "ands    r4, r4, #3\n"
        "beq     4f\n"
        "add.w   r4, r0, r4, lsl #2\n"
    "3:\n"
        /* gen_gran line_s1: tools/gen_gran.py writes these lines */
        "ldrsh.w r7, [r2, #2]\n"
        "vldr s4, [r2, #0]\n"
        "add.w r2, r2, #4\n"
        "vmov s5, r7\n"
        "vldr s8, [r0, #0]\n"
        "vcvt.f32.s16 s4, s4, #0\n"
        "vldr s9, [r1, #0]\n"
        "vcvt.f32.s32 s5, s5\n"
        "vmul.f32 s4, s4, s2\n"
        "vmul.f32 s5, s5, s2\n"
        "vmul.f32 s6, s4, s1\n"
        "vmul.f32 s7, s5, s1\n"
        "vadd.f32 s4, s4, s8\n"
        "vfma.f32 s6, s8, s0\n"
        "vfma.f32 s7, s9, s0\n"
        "vadd.f32 s5, s5, s9\n"
        "vstr s4, [r0, #0]\n"
        "add.w r0, r0, #4\n"
        "vcvt.s32.f32 s6, s6, #26\n"
        "vcvt.s32.f32 s7, s7, #26\n"
        "vstr s5, [r1, #0]\n"
        "add.w r1, r1, #4\n"
        "vmov r6, r7, s6, s7\n"
        "strd r6, r7, [r3, #0]\n"
        "eor.w r6, r6, r6, asr #31\n"
        "orr.w r5, r5, r6\n"
        "eor.w r7, r7, r7, asr #31\n"
        "orr.w r5, r5, r7\n"
        "add.w r3, r3, #8\n"
        /* gen_gran end */
        "cmp.w   r0, r4\n"
        "bne.w   3b\n"
    "4:\n"
        "mov     r0, r5\n"
        "vpop    {d8-d13}\n"
        "pop     {r4-r11, pc}\n");
}
__attribute__((naked, noinline)) static uint32_t line_m(float *l __attribute__((unused)), float *r __attribute__((unused)), const int16_t *a __attribute__((unused)),
                                                        int32_t *o __attribute__((unused)), unsigned n __attribute__((unused)), float gs __attribute__((unused)),
                                                        float gf __attribute__((unused)), float sc __attribute__((unused)))
{
    __asm__ volatile(
        "push    {r4-r11, lr}\n"
        "vpush   {d8-d13}\n"
        "ldr     r12, [sp, #84]\n"          /* n */
        "movs    r5, #0\n"
        "bics    r4, r12, #7\n"
        "beq     2f\n"
        "add.w   r4, r0, r4, lsl #2\n"
        ".balign 8\n"
    "1:\n"
        /* gen_gran line_m8: tools/gen_gran.py writes these lines */
        "vldr s5, [r2, #0]\n"
        "vldr s7, [r2, #4]\n"
        "vcvt.f32.s16 s5, s5, #0\n"
        "vldr s11, [r2, #8]\n"
        "vcvt.f32.s16 s7, s7, #0\n"
        "vldr s6, [r0, #0]\n"
        "vcvt.f32.s16 s11, s11, #0\n"
        "vldr s13, [r2, #12]\n"
        "vmul.f32 s5, s5, s2\n"
        "vldr s8, [r0, #4]\n"
        "vmul.f32 s7, s7, s2\n"
        "vldr s17, [r2, #16]\n"
        "vcvt.f32.s16 s13, s13, #0\n"
        "vldr s12, [r0, #8]\n"
        "vmul.f32 s3, s5, s1\n"
        "vldr s19, [r2, #20]\n"
        "vmul.f32 s4, s7, s1\n"
        "vldr s14, [r0, #12]\n"
        "vmul.f32 s11, s11, s2\n"
        "vldr s23, [r2, #24]\n"
        "vfma.f32 s3, s6, s0\n"
        "vldr s18, [r0, #16]\n"
        "vfma.f32 s4, s8, s0\n"
        "vldr s25, [r2, #28]\n"
        "vmul.f32 s13, s13, s2\n"
        "vldr s20, [r0, #20]\n"
        "vmul.f32 s9, s11, s1\n"
        "vldr s24, [r0, #24]\n"
        "vcvt.s32.f32 s3, s3, #26\n"
        "vldr s26, [r0, #28]\n"
        "vcvt.f32.s16 s17, s17, #0\n"
        "add.w r2, r2, #32\n"
        "vcvt.s32.f32 s4, s4, #26\n"
        "vmul.f32 s10, s13, s1\n"
        "vfma.f32 s9, s12, s0\n"
        "vcvt.f32.s16 s19, s19, #0\n"
        "vmul.f32 s17, s17, s2\n"
        "vmov r6, r7, s3, s4\n"
        "vfma.f32 s10, s14, s0\n"
        "vmul.f32 s19, s19, s2\n"
        "strd r6, r7, [r3, #0]\n"
        "vcvt.s32.f32 s9, s9, #26\n"
        "eor.w r6, r6, r6, asr #31\n"
        "vmul.f32 s15, s17, s1\n"
        "orr.w r5, r5, r6\n"
        "vcvt.f32.s16 s23, s23, #0\n"
        "eor.w r7, r7, r7, asr #31\n"
        "vadd.f32 s5, s5, s6\n"
        "orr.w r5, r5, r7\n"
        "vcvt.s32.f32 s10, s10, #26\n"
        "vmul.f32 s16, s19, s1\n"
        "vfma.f32 s15, s18, s0\n"
        "vstr s5, [r0, #0]\n"
        "vcvt.f32.s16 s25, s25, #0\n"
        "vadd.f32 s7, s7, s8\n"
        "vmul.f32 s23, s23, s2\n"
        "vmov r8, r9, s9, s10\n"
        "vfma.f32 s16, s20, s0\n"
        "vstr s7, [r0, #4]\n"
        "vmul.f32 s25, s25, s2\n"
        "strd r8, r9, [r3, #8]\n"
        "vadd.f32 s11, s11, s12\n"
        "eor.w r8, r8, r8, asr #31\n"
        "vcvt.s32.f32 s15, s15, #26\n"
        "orr.w r5, r5, r8\n"
        "vmul.f32 s21, s23, s1\n"
        "eor.w r9, r9, r9, asr #31\n"
        "vadd.f32 s13, s13, s14\n"
        "vstr s11, [r0, #8]\n"
        "vcvt.s32.f32 s16, s16, #26\n"
        "orr.w r5, r5, r9\n"
        "vmul.f32 s22, s25, s1\n"
        "vfma.f32 s21, s24, s0\n"
        "vstr s13, [r0, #12]\n"
        "vadd.f32 s17, s17, s18\n"
        "vmov r10, r11, s15, s16\n"
        "vfma.f32 s22, s26, s0\n"
        "vadd.f32 s19, s19, s20\n"
        "strd r10, r11, [r3, #16]\n"
        "vcvt.s32.f32 s21, s21, #26\n"
        "vstr s17, [r0, #16]\n"
        "eor.w r10, r10, r10, asr #31\n"
        "eor.w r11, r11, r11, asr #31\n"
        "vcvt.s32.f32 s22, s22, #26\n"
        "vstr s19, [r0, #20]\n"
        "orr.w r5, r5, r10\n"
        "vadd.f32 s23, s23, s24\n"
        "orr.w r5, r5, r11\n"
        "vadd.f32 s25, s25, s26\n"
        "vmov r12, lr, s21, s22\n"
        "vstr s23, [r0, #24]\n"
        "strd r12, lr, [r3, #24]\n"
        "eor.w r12, r12, r12, asr #31\n"
        "vstr s25, [r0, #28]\n"
        "orr.w r5, r5, r12\n"
        "eor.w lr, lr, lr, asr #31\n"
        "add.w r0, r0, #32\n"
        "orr.w r5, r5, lr\n"
        "add.w r3, r3, #32\n"
        /* gen_gran end */
        "cmp.w   r0, r4\n"
        "bne.w   1b\n"
    "2:\n"                                    /* the last n % 8 */
        "ldr     r4, [sp, #84]\n"
        "ands    r4, r4, #7\n"
        "beq     4f\n"
        "add.w   r4, r0, r4, lsl #2\n"
    "3:\n"
        /* gen_gran line_m1: tools/gen_gran.py writes these lines */
        "vldr s5, [r2, #0]\n"
        "add.w r2, r2, #4\n"
        "vldr s6, [r0, #0]\n"
        "vcvt.f32.s16 s5, s5, #0\n"
        "vmul.f32 s5, s5, s2\n"
        "vmul.f32 s3, s5, s1\n"
        "vadd.f32 s5, s5, s6\n"
        "vfma.f32 s3, s6, s0\n"
        "vstr s5, [r0, #0]\n"
        "add.w r0, r0, #4\n"
        "vcvt.s32.f32 s3, s3, #26\n"
        "vmov r6, s3\n"
        "str r6, [r3, #0]\n"
        "eor.w r6, r6, r6, asr #31\n"
        "orr.w r5, r5, r6\n"
        "add.w r3, r3, #4\n"
        /* gen_gran end */
        "cmp.w   r0, r4\n"
        "bne.w   3b\n"
    "4:\n"
        "mov     r0, r5\n"
        "vpop    {d8-d13}\n"
        "pop     {r4-r11, pc}\n");
}
__attribute__((naked, noinline)) static uint32_t ping_s(float *l __attribute__((unused)), float *r __attribute__((unused)), const int16_t *a __attribute__((unused)),
                                                        const int16_t *b __attribute__((unused)), int32_t *o __attribute__((unused)), unsigned n __attribute__((unused)),
                                                        float gs __attribute__((unused)), float gf __attribute__((unused)), float ca __attribute__((unused)),
                                                        float cb __attribute__((unused)))
{
    __asm__ volatile(
        "push    {r4-r11, lr}\n"
        "vpush   {d8-d13}\n"
        "ldrd    r4, r12, [sp, #84]\n"      /* o, n */
        "movs    r5, #0\n"
        "bics    r6, r12, #3\n"
        "beq     2f\n"
        "add.w   r6, r0, r6, lsl #2\n"
        ".balign 8\n"
    "1:\n"
        /* gen_gran ping_s4: tools/gen_gran.py writes these lines */
        "ldrsh.w r7, [r3, #2]\n"
        "ldrsh.w r9, [r3, #6]\n"
        "vmov s5, r7\n"
        "vldr s4, [r3, #0]\n"
        "vcvt.f32.s32 s5, s5\n"
        "ldrsh.w r11, [r3, #10]\n"
        "vmov s11, r9\n"
        "vldr s10, [r3, #4]\n"
        "vcvt.f32.s32 s11, s11\n"
        "ldrsh.w lr, [r3, #14]\n"
        "vcvt.f32.s16 s4, s4, #0\n"
        "vldr s8, [r1, #0]\n"
        "vmul.f32 s5, s5, s3\n"
        "vldr s16, [r3, #8]\n"
        "vmov s17, r11\n"
        "vldr s14, [r1, #4]\n"
        "vcvt.f32.s32 s17, s17\n"
        "vldr s22, [r3, #12]\n"
        "vcvt.f32.s16 s10, s10, #0\n"
        "vldr s20, [r1, #8]\n"
        "vmul.f32 s11, s11, s3\n"
        "vldr s7, [r0, #0]\n"
        "vmov s23, lr\n"
        "vldr s26, [r1, #12]\n"
        "vmul.f32 s4, s4, s3\n"
        "vldr s13, [r0, #4]\n"
        "vadd.f32 s9, s5, s8\n"
        "vldr s19, [r0, #8]\n"
        "vcvt.f32.s32 s23, s23\n"
        "vldr s25, [r0, #12]\n"
        "vcvt.f32.s16 s16, s16, #0\n"
        "vldr s6, [r2, #0]\n"
        "vmul.f32 s17, s17, s3\n"
        "vldr s12, [r2, #4]\n"
        "vmul.f32 s10, s10, s3\n"
        "vldr s18, [r2, #8]\n"
        "vadd.f32 s15, s11, s14\n"
        "vldr s24, [r2, #12]\n"
        "vmul.f32 s4, s4, s1\n"
        "vstr s9, [r1, #0]\n"
        "vmul.f32 s5, s5, s1\n"
        "add.w r2, r2, #16\n"
        "vcvt.f32.s16 s22, s22, #0\n"
        "vstr s15, [r1, #4]\n"
        "vmul.f32 s23, s23, s3\n"
        "add.w r3, r3, #16\n"
        "vmul.f32 s16, s16, s3\n"
        "vadd.f32 s21, s17, s20\n"
        "vmul.f32 s10, s10, s1\n"
        "vmul.f32 s11, s11, s1\n"
        "vfma.f32 s4, s7, s0\n"
        "vstr s21, [r1, #8]\n"
        "vfma.f32 s5, s8, s0\n"
        "vmul.f32 s22, s22, s3\n"
        "vadd.f32 s27, s23, s26\n"
        "vmul.f32 s16, s16, s1\n"
        "vmul.f32 s17, s17, s1\n"
        "vfma.f32 s10, s13, s0\n"
        "vstr s27, [r1, #12]\n"
        "vfma.f32 s11, s14, s0\n"
        "add.w r1, r1, #16\n"
        "vmul.f32 s22, s22, s1\n"
        "vmul.f32 s23, s23, s1\n"
        "vcvt.s32.f32 s4, s4, #26\n"
        "vcvt.s32.f32 s5, s5, #26\n"
        "vfma.f32 s16, s19, s0\n"
        "vfma.f32 s17, s20, s0\n"
        "vcvt.s32.f32 s10, s10, #26\n"
        "vcvt.s32.f32 s11, s11, #26\n"
        "vfma.f32 s22, s25, s0\n"
        "vfma.f32 s23, s26, s0\n"
        "vmov r7, r8, s4, s5\n"
        "vcvt.s32.f32 s16, s16, #26\n"
        "vcvt.s32.f32 s17, s17, #26\n"
        "strd r7, r8, [r4, #0]\n"
        "vmov r9, r10, s10, s11\n"
        "eor.w r7, r7, r7, asr #31\n"
        "vcvt.f32.s16 s6, s6, #0\n"
        "orr.w r5, r5, r7\n"
        "vcvt.f32.s16 s12, s12, #0\n"
        "strd r9, r10, [r4, #8]\n"
        "vcvt.f32.s16 s18, s18, #0\n"
        "eor.w r8, r8, r8, asr #31\n"
        "vcvt.f32.s16 s24, s24, #0\n"
        "orr.w r5, r5, r8\n"
        "vcvt.s32.f32 s22, s22, #26\n"
        "eor.w r9, r9, r9, asr #31\n"
        "vcvt.s32.f32 s23, s23, #26\n"
        "orr.w r5, r5, r9\n"
        "vmov r11, r12, s16, s17\n"
        "eor.w r10, r10, r10, asr #31\n"
        "vfma.f32 s7, s6, s2\n"
        "orr.w r5, r5, r10\n"
        "vfma.f32 s13, s12, s2\n"
        "strd r11, r12, [r4, #16]\n"
        "vfma.f32 s19, s18, s2\n"
        "eor.w r11, r11, r11, asr #31\n"
        "vfma.f32 s25, s24, s2\n"
        "orr.w r5, r5, r11\n"
        "vmov lr, r7, s22, s23\n"
        "eor.w r12, r12, r12, asr #31\n"
        "vstr s7, [r0, #0]\n"
        "orr.w r5, r5, r12\n"
        "strd lr, r7, [r4, #24]\n"
        "eor.w lr, lr, lr, asr #31\n"
        "vstr s13, [r0, #4]\n"
        "orr.w r5, r5, lr\n"
        "vstr s19, [r0, #8]\n"
        "eor.w r7, r7, r7, asr #31\n"
        "vstr s25, [r0, #12]\n"
        "orr.w r5, r5, r7\n"
        "add.w r0, r0, #16\n"
        "add.w r4, r4, #32\n"
        /* gen_gran end */
        "cmp.w   r0, r6\n"
        "bne.w   1b\n"
    "2:\n"                                    /* the last n % 4 */
        "ldr     r6, [sp, #88]\n"
        "ands    r6, r6, #3\n"
        "beq     4f\n"
        "add.w   r6, r0, r6, lsl #2\n"
    "3:\n"
        /* gen_gran ping_s1: tools/gen_gran.py writes these lines */
        "ldrsh.w r7, [r3, #2]\n"
        "vldr s4, [r3, #0]\n"
        "add.w r3, r3, #4\n"
        "vmov s5, r7\n"
        "vldr s8, [r1, #0]\n"
        "vcvt.f32.s32 s5, s5\n"
        "vldr s7, [r0, #0]\n"
        "vcvt.f32.s16 s4, s4, #0\n"
        "vldr s6, [r2, #0]\n"
        "add.w r2, r2, #4\n"
        "vmul.f32 s5, s5, s3\n"
        "vmul.f32 s4, s4, s3\n"
        "vcvt.f32.s16 s6, s6, #0\n"
        "vadd.f32 s9, s5, s8\n"
        "vmul.f32 s4, s4, s1\n"
        "vmul.f32 s5, s5, s1\n"
        "vstr s9, [r1, #0]\n"
        "add.w r1, r1, #4\n"
        "vfma.f32 s4, s7, s0\n"
        "vfma.f32 s5, s8, s0\n"
        "vfma.f32 s7, s6, s2\n"
        "vcvt.s32.f32 s4, s4, #26\n"
        "vcvt.s32.f32 s5, s5, #26\n"
        "vstr s7, [r0, #0]\n"
        "add.w r0, r0, #4\n"
        "vmov r7, r8, s4, s5\n"
        "strd r7, r8, [r4, #0]\n"
        "eor.w r7, r7, r7, asr #31\n"
        "orr.w r5, r5, r7\n"
        "eor.w r8, r8, r8, asr #31\n"
        "orr.w r5, r5, r8\n"
        "add.w r4, r4, #8\n"
        /* gen_gran end */
        "cmp.w   r0, r6\n"
        "bne.w   3b\n"
    "4:\n"
        "mov     r0, r5\n"
        "vpop    {d8-d13}\n"
        "pop     {r4-r11, pc}\n");
}
__attribute__((naked, noinline)) static uint32_t ping_m(float *l __attribute__((unused)), float *r __attribute__((unused)), const int16_t *a __attribute__((unused)),
                                                        const int16_t *b __attribute__((unused)), int32_t *o __attribute__((unused)), unsigned n __attribute__((unused)),
                                                        float gs __attribute__((unused)), float gf __attribute__((unused)), float ca __attribute__((unused)),
                                                        float cb __attribute__((unused)))
{
    __asm__ volatile(
        "push    {r4-r10, lr}\n"
        "vpush   {d8-d9}\n"
        "ldrd    r4, r12, [sp, #48]\n"      /* o, n */
        "movs    r5, #0\n"
        "bics    r6, r12, #3\n"
        "beq     2f\n"
        "add.w   r6, r0, r6, lsl #2\n"
        ".balign 8\n"
    "1:\n"
        /* gen_gran ping_m4: tools/gen_gran.py writes these lines */
        "ldrsh.w r7, [r3, #2]\n"
        "ldrsh.w r8, [r3, #6]\n"
        "vmov s4, r7\n"
        "ldrsh.w r9, [r3, #10]\n"
        "vmov s5, r8\n"
        "ldrsh.w r10, [r3, #14]\n"
        "vcvt.f32.s32 s4, s4\n"
        "vldr s8, [r0, #0]\n"
        "vcvt.f32.s32 s5, s5\n"
        "vldr s9, [r0, #4]\n"
        "vmov s12, r9\n"
        "vldr s16, [r0, #8]\n"
        "vmov s13, r10\n"
        "vldr s17, [r0, #12]\n"
        "vcvt.f32.s32 s12, s12\n"
        "vldr s6, [r2, #0]\n"
        "vcvt.f32.s32 s13, s13\n"
        "vldr s7, [r2, #4]\n"
        "vmul.f32 s4, s4, s3\n"
        "vldr s14, [r2, #8]\n"
        "vmul.f32 s5, s5, s3\n"
        "vldr s15, [r2, #12]\n"
        "vmul.f32 s12, s12, s3\n"
        "add.w r2, r2, #16\n"
        "vmul.f32 s13, s13, s3\n"
        "add.w r3, r3, #16\n"
        "vadd.f32 s10, s4, s8\n"
        "vadd.f32 s11, s5, s9\n"
        "vadd.f32 s18, s12, s16\n"
        "vadd.f32 s19, s13, s17\n"
        "vstr s10, [r1, #0]\n"
        "vmul.f32 s4, s4, s1\n"
        "vstr s11, [r1, #4]\n"
        "vmul.f32 s5, s5, s1\n"
        "vstr s18, [r1, #8]\n"
        "vmul.f32 s12, s12, s1\n"
        "vstr s19, [r1, #12]\n"
        "vmul.f32 s13, s13, s1\n"
        "add.w r1, r1, #16\n"
        "vfma.f32 s4, s8, s0\n"
        "vfma.f32 s5, s9, s0\n"
        "vfma.f32 s12, s16, s0\n"
        "vfma.f32 s13, s17, s0\n"
        "vcvt.s32.f32 s4, s4, #26\n"
        "vcvt.s32.f32 s5, s5, #26\n"
        "vcvt.f32.s16 s6, s6, #0\n"
        "vcvt.f32.s16 s7, s7, #0\n"
        "vcvt.f32.s16 s14, s14, #0\n"
        "vcvt.s32.f32 s12, s12, #26\n"
        "vcvt.f32.s16 s15, s15, #0\n"
        "vcvt.s32.f32 s13, s13, #26\n"
        "vmov r7, r8, s4, s5\n"
        "vfma.f32 s8, s6, s2\n"
        "vfma.f32 s9, s7, s2\n"
        "strd r7, r8, [r4, #0]\n"
        "vfma.f32 s16, s14, s2\n"
        "eor.w r7, r7, r7, asr #31\n"
        "vfma.f32 s17, s15, s2\n"
        "orr.w r5, r5, r7\n"
        "vmov r9, r10, s12, s13\n"
        "eor.w r8, r8, r8, asr #31\n"
        "vstr s8, [r0, #0]\n"
        "orr.w r5, r5, r8\n"
        "strd r9, r10, [r4, #8]\n"
        "eor.w r9, r9, r9, asr #31\n"
        "vstr s9, [r0, #4]\n"
        "orr.w r5, r5, r9\n"
        "vstr s16, [r0, #8]\n"
        "eor.w r10, r10, r10, asr #31\n"
        "vstr s17, [r0, #12]\n"
        "orr.w r5, r5, r10\n"
        "add.w r0, r0, #16\n"
        "add.w r4, r4, #16\n"
        /* gen_gran end */
        "cmp.w   r0, r6\n"
        "bne.w   1b\n"
    "2:\n"                                    /* the last n % 4 */
        "ldr     r6, [sp, #52]\n"
        "ands    r6, r6, #3\n"
        "beq     4f\n"
        "add.w   r6, r0, r6, lsl #2\n"
    "3:\n"
        /* gen_gran ping_m1: tools/gen_gran.py writes these lines */
        "ldrsh.w r7, [r3, #2]\n"
        "add.w r3, r3, #4\n"
        "vldr s8, [r0, #0]\n"
        "vmov s4, r7\n"
        "vldr s6, [r2, #0]\n"
        "vcvt.f32.s32 s4, s4\n"
        "add.w r2, r2, #4\n"
        "vcvt.f32.s16 s6, s6, #0\n"
        "vmul.f32 s4, s4, s3\n"
        "vadd.f32 s10, s4, s8\n"
        "vmul.f32 s4, s4, s1\n"
        "vstr s10, [r1, #0]\n"
        "add.w r1, r1, #4\n"
        "vfma.f32 s4, s8, s0\n"
        "vfma.f32 s8, s6, s2\n"
        "vcvt.s32.f32 s4, s4, #26\n"
        "vstr s8, [r0, #0]\n"
        "add.w r0, r0, #4\n"
        "vmov r7, s4\n"
        "str r7, [r4, #0]\n"
        "eor.w r7, r7, r7, asr #31\n"
        "orr.w r5, r5, r7\n"
        "add.w r4, r4, #4\n"
        /* gen_gran end */
        "cmp.w   r0, r6\n"
        "bne.w   3b\n"
    "4:\n"
        "mov     r0, r5\n"
        "vpop    {d8-d9}\n"
        "pop     {r4-r10, pc}\n");
}
PLAIN(fuse_0m, line_m, 1)
PLAIN(fuse_0s, line_s, 2)
FUSE4(fuse_0, FILT_OFF)
FUSE6(fuse_1, FILT_ON)
FUSE6(fuse_2, FILT_DELAY)
/* the kernels, the line's two pieces one after the other. They take two frames a turn: a line at an odd place (a Time that something
   moves, stopped just there) goes through the C */
static inline __attribute__((always_inline)) uint32_t kerns(struct pfx_state *t, float *l, float *r, const struct span *s, int32_t *o,
                                                            float gs, float gf, const int fl, const int st, const int mv, kern_fn k,
                                                            fuse_fn c)
{
    const unsigned na = s->na, w = st ? 4 : 2;
    if ((na & 1u) || (mv && (gs != t->gs || gf != t->gf || t->k_to[KM] != t->k[KM])))
        return c(t, l, r, s, o, gs, gf);
    float p[20], *z = fl == FILT_ON ? t->z : t->s;
    put(p, t->k, 6);
    put(p + 6, z, (int)w);
    p[6 + w] = gs, p[7 + w] = gf, p[8 + w] = s->sc[0];
    if (mv)
        steps(t, p + 9 + w);
    uint32_t acc = na ? k(l, r, s->p[0], 0, o, na, p) : 0u;
    if (na != N) {
        p[8 + w] = s->sc[1];
        acc |= k(l + na, r + na, s->p[1], 0, o + (st ? 2 : 1) * na, N - na, p);
    }
    put(z, p + 6, (int)w);
    return acc;
}
#define KERN(name, fl, st, mv, k)                                                                                       \
    static uint32_t name##_k(struct pfx_state *t, float *l, float *r, const struct span *s, int32_t *o, float gs, float gf) \
    { return kerns(t, l, r, s, o, gs, gf, fl, st, mv, k, name); }
KERN(fuse_1m, FILT_ON, 0, 0, on_m) KERN(fuse_1s, FILT_ON, 1, 0, on_s) KERN(fuse_1mv, FILT_ON, 0, 1, on_mv) KERN(fuse_1sv, FILT_ON, 1, 1, on_sv)
KERN(fuse_2m, FILT_DELAY, 0, 0, in_m) KERN(fuse_2s, FILT_DELAY, 1, 0, in_s) KERN(fuse_2mv, FILT_DELAY, 0, 1, in_mv) KERN(fuse_2sv, FILT_DELAY, 1, 1, in_sv)
#define ROW(name) {{name##m, name##s}, {name##mv, name##sv}, {name##mg, name##sg}}
#define ROWK(name) {{name##m_k, name##s_k}, {name##mv_k, name##sv_k}, {name##mg, name##sg}}
static const fuse_fn fuses[3][3][2] = {ROW(fuse_0), ROWK(fuse_1), ROWK(fuse_2)};

/* The same with Ping-Pong: s1 is the near point (heard on the left), s2 the far one (heard on the right, and fed back on both
   sides). st 0: the pad's sound is one channel, so both sides of the line hold the same; what is heard is two all the same */
static inline __attribute__((always_inline)) uint32_t ping(struct pfx_state *t, float *l, float *r, const struct span *s1,
                                                           const struct span *s2, int32_t *o, float gs, float gf, const int fl,
                                                           const int st, const int move, const int gl)
{
    float ka = t->k[KA], kb = t->k[KB], kc = t->k[KC], kd = t->k[KD], ks = t->k[KS], km = t->k[KM], v[6] = {0};
    float *z = fl == FILT_ON ? t->z : t->s, a1 = z[0], a2 = z[1], b1 = z[2], b2 = z[3], c1 = t->p[0], c2 = t->p[1], ds = 0.0f, df = 0.0f;
    if (move) {
        for (int j = 0; j < 6 && fl; j++)
            v[j] = (t->k_to[j] - t->k[j]) * (1.0f / N);
        ds = (gs - t->gs) * (1.0f / N), df = (gf - t->gf) * (1.0f / N);
        gs = t->gs, gf = t->gf;
    }
    uint32_t acc = 0, h1 = gl ? s1->ph : 0u, h2 = gl ? s2->ph : 0u;
    const uint32_t i1 = s1->inc, i2 = s2->inc;
    const int16_t *a = s1->p[0], *b = s2->p[0];
    float ca = s1->sc[0], cb = s2->sc[0];
    unsigned na = gl ? N : s1->na, nb = gl ? N : s2->na;
    for (unsigned n = N, c; n; n -= c) {
        c = na < nb ? na : nb;
        c = c < n ? c : n;
        for (const float *e = l + c; l != e;) {
            int32_t v1, v2, w2 = 0;
            if (gl) {
                const word_t *at = (const word_t *)a + (h1 >> PB);
                uint32_t f = h1 & ((1u << PB) - 1u), w = f * 0xffffu + (1u << PB);
                v1 = smuad(PAIR_L(at[0], at[1]), w);
                at = (const word_t *)b + (h2 >> PB);
                f = h2 & ((1u << PB) - 1u), w = f * 0xffffu + (1u << PB);
                const uint32_t b0 = at[0], b1w = at[1];
                v2 = smuad(PAIR_R(b0, b1w), w);
                if (st)
                    w2 = smuad(PAIR_L(b0, b1w), w);
                h1 += i1, h2 += i2;
            } else {
                v1 = a[0], v2 = b[1];
                if (st)
                    w2 = b[0];
                a += 2, b += 2;
            }
            float x = (float)v1 * ca, y = (float)v2 * cb, w = st ? (float)w2 * cb : 0.0f, dl = *l, dr = st ? *r : 0.0f;
            if (move) {
                if (fl)
                    ka += v[KA], kb += v[KB], kc += v[KC], kd += v[KD], ks += v[KS], km += v[KM];
                gs += ds, gf += df;
            }
            if (fl == FILT_ON) {
                SVF(dl, a1, a2, dl);
                if (st)
                    SVF(dr, b1, b2, dr);
            }
            if (fl == FILT_DELAY) {
                SVF(x, a1, a2, x);
                SVF(y, b1, b2, y);
                if (st)
                    SVF(w, c1, c2, w);
            }
            *l++ = dl + x;
            *r++ = (st ? dr : dl) + y;
            const int32_t u = to_q26(dl * gs + (st ? w : y) * gf);
            *o++ = u;
            acc |= (uint32_t)(u ^ (u >> 31));
            if (st) {
                const int32_t g = to_q26(dr * gs + y * gf);
                *o++ = g;
                acc |= (uint32_t)(g ^ (g >> 31));
            }
        }
        na -= c, nb -= c;
        if (!na)
            a = s1->p[1], ca = s1->sc[1], na = N;
        if (!nb)
            b = s2->p[1], cb = s2->sc[1], nb = N;
    }
    if (fl)
        z[0] = a1, z[1] = a2, z[2] = b1, z[3] = b2;
    t->p[0] = c1, t->p[1] = c2;
    return acc;
}
typedef uint32_t (*ping_fn)(struct pfx_state *t, float *l, float *r, const struct span *s1, const struct span *s2, int32_t *o, float gs,
                            float gf);
#define PING(name, fl, st, mv)                                                                                          \
    static __attribute__((noipa)) uint32_t name(struct pfx_state *t, float *l, float *r, const struct span *s1, const struct span *s2, int32_t *o,     \
                         float gs, float gf)                                                                            \
    { return ping(t, l, r, s1, s2, o, gs, gf, fl, st, (mv) != 0, (mv) == 2); }
#define PING4(name, fl) PING(name##mv, fl, 0, 1) PING(name##sv, fl, 1, 1) PING(name##mg, fl, 0, 2) PING(name##sg, fl, 1, 2)
#define PING6(name, fl) PING(name##m, fl, 0, 0) PING(name##s, fl, 1, 0) PING4(name, fl)
/* ping's pieces, each at one place of either point's two */
#define PLAIN2(name, run, w)                                                                                            \
    static uint32_t name(struct pfx_state *t __attribute__((unused)), float *l, float *r, const struct span *s1,        \
                         const struct span *s2, int32_t *o, float gs, float gf)                                         \
    {                                                                                                                   \
        uint32_t acc = 0;                                                                                               \
        unsigned i = 0, j = 0, na = s1->na, nb = s2->na;                                                                \
        const int16_t *a = s1->p[0], *b = s2->p[0];                                                                     \
        for (unsigned n = N, c; n; n -= c) {                                                                            \
            c = na < nb ? na : nb;                                                                                      \
            c = c < n ? c : n;                                                                                          \
            acc |= run(l, r, a, b, o, c, gs, gf, s1->sc[i], s2->sc[j]);                                                 \
            l += c, r += c, o += (w) * c, a += 2u * c, b += 2u * c, na -= c, nb -= c;                                   \
            if (!na)                                                                                                    \
                a = s1->p[i = 1], na = N;                                                                               \
            if (!nb)                                                                                                    \
                b = s2->p[j = 1], nb = N;                                                                               \
        }                                                                                                               \
        return acc;                                                                                                     \
    }
PLAIN2(ping_0m, ping_m, 1)
PLAIN2(ping_0s, ping_s, 2)
PING4(ping_0, FILT_OFF)
PING6(ping_1, FILT_ON)
PING6(ping_2, FILT_DELAY)
static inline __attribute__((always_inline)) uint32_t kerns2(struct pfx_state *t, float *l, float *r, const struct span *s1, const struct span *s2,
                                                             int32_t *o, float gs, float gf, const int fl, const int st, const int mv,
                                                             kern_fn k, ping_fn c)
{
    unsigned na = s1->na, nb = s2->na;
    if (((na | nb) & 1u) || (mv && (gs != t->gs || gf != t->gf || t->k_to[KM] != t->k[KM])))
        return c(t, l, r, s1, s2, o, gs, gf);
    const int in = fl == FILT_DELAY, w = in || st ? 4 : 2, g = 6 + w + (in && st ? 2 : 0);
    float p[24], *z = in ? t->s : t->z;
    put(p, t->k, 6);
    put(p + 6, z, w);
    if (in && st)
        put(p + 10, t->p, 2);
    p[g] = gs, p[g + 1] = gf, p[g + 2] = s1->sc[0], p[g + 3] = s2->sc[0];
    if (mv)
        steps(t, p + g + 4);
    const int16_t *a = s1->p[0], *b = s2->p[0];
    uint32_t acc = 0;
    for (unsigned n = N, m; n; n -= m) {
        m = na < nb ? na : nb;
        m = m < n ? m : n;
        if (m)
            acc |= k(l, r, a, b, o, m, p);
        l += m, r += m, o += (st ? 2 : 1) * m, a += 2 * m, b += 2 * m, na -= m, nb -= m;
        if (!na)
            a = s1->p[1], p[g + 2] = s1->sc[1], na = N;
        if (!nb)
            b = s2->p[1], p[g + 3] = s2->sc[1], nb = N;
    }
    put(z, p + 6, w);
    if (in && st)
        put(t->p, p + 10, 2);
    return acc;
}
#define KERN2(name, fl, st, mv, k)                                                                                      \
    static uint32_t name##_k(struct pfx_state *t, float *l, float *r, const struct span *s1, const struct span *s2, int32_t *o, float gs, float gf) \
    { return kerns2(t, l, r, s1, s2, o, gs, gf, fl, st, mv, k, name); }
KERN2(ping_1m, FILT_ON, 0, 0, pon_m) KERN2(ping_1s, FILT_ON, 1, 0, pon_s) KERN2(ping_1mv, FILT_ON, 0, 1, pon_mv) KERN2(ping_1sv, FILT_ON, 1, 1, pon_sv)
KERN2(ping_2m, FILT_DELAY, 0, 0, pin_m) KERN2(ping_2s, FILT_DELAY, 1, 0, pin_s) KERN2(ping_2mv, FILT_DELAY, 0, 1, pin_mv) KERN2(ping_2sv, FILT_DELAY, 1, 1, pin_sv)
static const ping_fn pings[3][3][2] = {ROW(ping_0), ROWK(ping_1), ROWK(ping_2)};

/* ---- the glue ---- */

#define INS_AT (0x56800u + 0xb000u)                          /* insert.c's bank in master.c's block */
#define XF_AT  (0x56800u + 0x3d100u)                         /* filter.h XF_OFFSET: 2 x 512 floats, used inside one call */

struct ins_bank {                                            /* insert.c's */
    uint32_t magic, scan;
    struct ins_set set[16];
    struct ins_state st[16];
    uint8_t in_rsv[16];
    uint32_t in_on[16], in_at[16];                           /* insedit.c's: the blocks the pads' live inputs went in last */
};

uint8_t *master_block_b2(void);                              /* padshape.c */
void pdfx_note(const uint8_t *engine, struct pf *f, unsigned p);   /* padfx.c: pad p's note sources read again, its val[] too */
#define NOTE_SRC 0x7fu                                       /* struct pf_pad need: VEL, KEY, LFO 1, ENV, and room for more */
static struct pf *state_of(const uint8_t *m)
{
    const uint32_t j = *(const volatile uint32_t *)(m + J3_PTR_OFFSET);
    if (j < 0xc0000000u || j > 0xc4000000u - J3_BYTES)
        return 0;
    return pf_state((const uint8_t *)j);
}

/* The delay's Mode while its knob turns (t->turn): the repeats that rang when the turn began keep their time and their
   Ping-Pong whatever Modes go by, and the one it rests on is theirs once it has (page2.c PF_REST). Off feeds the delay no
   more at once. Nothing rang: every Mode at once, as when no knob moves it (a slot, a CC, a paste, a load) */
#define HOW   7u
#define RANG  8u
#define QUIET 16u
static int rings(const float *s);
static __attribute__((noinline)) void turned(struct pfx_state *t, const struct pd_pool *pool, unsigned q, unsigned on)
{
    const int ring = !t->fresh && !t->drop && INS_AUDIO_BLOCKS - t->stamp < 2u &&       /* (else pfx_run starts clean) */
                     ((pool && PD_RINGS(pool, q)) || (t->f && (rings(t->s) || (t->pp && rings(t->p)))));
    unsigned how = t->how;
    const unsigned left = --t->turn;
    if (!ring)
        how = (how & HOW) | QUIET;
    else if (!(how & (RANG | QUIET)))
        how |= RANG;
    if (on && !(how & RANG))
        how = QUIET | on;
    t->how = (uint8_t)(left ? how : how & HOW);
}

static void values(struct pfx_in *in, struct pf *f, unsigned q)
{
    const float *v = f->p[q].val;
    struct pfx_state *t = &f->snd.st[q];
    const unsigned mode = (unsigned)v[PF_MODE], filt = (unsigned)v[PF_FILT], sync = (unsigned)v[PF_SYNC], on = (unsigned)v[PF_DMODE];
    if (__builtin_expect(t->turn, 0))
        turned(t, f->snd.pool, q, on);
    else if (on)
        t->how = (uint8_t)on;
    const unsigned how = dm_bits(t->how & HOW);                    /* (Off: what still rings goes on as it was) */
    in->cutoff = minf(maxf(v[PF_CUT], 0.0f), 1.0f);
    in->res = minf(maxf(v[PF_RES], 0.0f), 1.0f);
    in->fb = minf(maxf(v[PF_FB], 0.0f), 1.0f);
    in->send = on ? minf(maxf(v[PF_SEND], 0.0f), 1.0f) : 0.0f;
    in->mode = mode < 4u ? mode : PFX_LP;                    /* (a project file may hold anything) */
    in->filt = filt < 3u ? filt : FILT_OFF;
    in->sync = !(how & DM_SYNC) ? SYNC_FREE : sync < 17u ? sync : 16u;
    in->bpm = how & DM_SYNC ? f->snd.bpm : minf(maxf(v[PF_TIME], 0.0f), 1.0f);
    in->ping = how & DM_PING;
}

/* the pad's mix with one channel (stock leaves the second out while every voice is mono and centred): stock's own
   "both channels, please" on its buffer object - the engine's mix scratch, 1 for a Sample / Multi pad, 0 for a Clip /
   Slicer one - so the sends and the bus take two from here. 0: not found (never seen): the pad goes on in one */
#define ENG_BUSES  0x128e0u
#define FN(addr)   ((addr) | 1u)
#define fw_scratch ((uint32_t *(*)(uint32_t bufs, int k))FN(0x0805f3a4))
#define fw_both    ((void (*)(uint32_t *buf, float **l, float **r))FN(0x0804d9c0))
static BANK2 float *both(const uint8_t *engine, const float *l)
{
    for (int k = 0; k < 2; k++) {
        uint32_t *o = fw_scratch((uint32_t)engine + ENG_BUSES, k);
        if (o[2] == (uint32_t)l && o[3] && !(o[3] & 3u)) {
            float *a, *b;
            fw_both(o, &a, &b);
            return b;
        }
    }
    return 0;
}

static __attribute__((noinline)) void marks_on(struct ins_bank *b, struct pfx_bank *p, unsigned q)
{
    struct ins_state *s = &b->st[q];
    if (!(s->fade & PFX_FADE)) {
        s->fade |= PFX_FADE;                                 /* first: insert_tick then leaves the model byte alone */
        s->type |= PFX_TYPE;
        b->in_at[q] ^= PFX_AT;
    }
    if (b->set[q].type == INS_OFF)
        b->set[q].model |= PFX_MODEL;
    p->have |= 1u << q;
}

static __attribute__((noinline)) void marks_off(struct ins_bank *b, struct pfx_bank *p, unsigned q)
{
    struct ins_state *s = &b->st[q];
    if (s->fade & PFX_FADE) {
        s->fade &= (uint8_t)~PFX_FADE;
        b->in_at[q] ^= PFX_AT;
    }
    if (!(s->fade & SCR_FADE)) {                             /* (2.13: a pad that a script hears keeps a buffer of its own) */
        s->type &= (uint8_t)~PFX_TYPE;
        if (b->set[q].type == INS_OFF)
            b->set[q].model &= (uint8_t)~PFX_MODEL;
    }
    if ((b->set[q].input & 0xc3u) == PFX_LIVE)
        b->set[q].input = IN_OFF;
    p->have &= ~(1u << q);
}

/* a sound that is no number (nothing known makes one) doesn't stay in a filter */
static inline void sane(float *s)
{
    if (!(s[0] * s[0] + s[1] * s[1] + s[2] * s[2] + s[3] * s[3] < 1.0e12f))
        s[0] = s[1] = s[2] = s[3] = 0.0f;
}

/* could the pad's next note switch the filter or the delay on by itself (VEL, KEY, ENV, LFO 1 on Filter, on Send, on the delay's
   Mode)? The tick comes before the block's notes: such a pad keeps its marks, or the note's first block would go by without */
static int by_note(const struct pf_pad *d)
{
    return (d->need & NOTE_SRC) && (d->mods & (1u << PF_FILT | 1u << PF_SEND | 1u << PF_DMODE)) &&
           ((d->mods >> PF_FILT & 1u) || pf_sends(d->val, d->mods));
}

static int rings(const float *s)
{
    const float e = 1.0f / 8192.0f;
    return s[0] > e || s[0] < -e || s[1] > e || s[1] < -e || s[2] > e || s[2] < -e || s[3] > e || s[3] < -e;
}

static BANK2 int sounds(const float *l, const float *r)      /* anything but zeros: a pad that sounds answers at once */
{
    for (const uint32_t *x = (const uint32_t *)l, *e = x + N; ; x = (const uint32_t *)r, e = x + N, r = 0) {
        for (; x != e; x += 8)
            if ((x[0] | x[1] | x[2] | x[3] | x[4] | x[5] | x[6] | x[7]) << 1)
                return 1;
        if (!r)
            return 0;
    }
}

void pfx_look(const uint8_t *m, unsigned q)
{
    struct pf *f = state_of(m);
    if (f)
        __atomic_fetch_or(&f->dirty, (uint16_t)(1u << q), __ATOMIC_SEQ_CST);
}

void pfx_tick(const uint8_t *engine, struct pf *f)
{
    struct pfx_bank *p = &f->snd;
    const uint32_t ask = f->drop ? __atomic_exchange_n(&f->drop, 0, __ATOMIC_SEQ_CST) : 0u;
    unsigned go = f->used | p->have | f->full | ask, full = 0;
    if (!go)
        return;
    uint8_t *m = master_block_b2();
    struct ins_bank *b = (struct ins_bank *)(m + INS_AT);
    if (!m || b->magic != INS_MAGIC)
        return;
    const uint32_t now = INS_AUDIO_BLOCKS;
    struct pd_pool *pool = p->pool;
    p->engine = engine;
    /* A pad that is on and silent is as the tick before left it, so there is nothing to do (2.11) but for: one whose stage ran in the last two
       blocks (it may ring, or have stopped); one with a slot; one a task wrote to (dirty); one that waits for memory; and the pad insert_tick has
       just read again, whose marks it may have changed */
    const uint32_t ran = p->ran;
    const unsigned dirty = f->dirty ? __atomic_exchange_n(&f->dirty, 0, __ATOMIC_SEQ_CST) : 0u;
    go &= ran | p->was | dirty | f->modp | ~p->have | ask | f->full | 1u << ((b->scan - 1u) & 15u);
    p->was = ran;
    p->ran = 0;
    p->bpm = *(const float *)(engine + 0x18u);               /* where stock's delay reads it (FUN_080547e4) */
    for (; go; go &= go - 1u) {
        const unsigned q = (unsigned)__builtin_ctz(go);
        const float *v = f->p[q].val;
        struct pfx_state *t = &p->st[q];
        const int want = v[PF_FILT] == (float)FILT_ON || pf_sends(v, 0u) || by_note(&f->p[q]), have = (int)(p->have >> q & 1u);
        if (!(want | have))
            continue;
        const int gap = now - t->stamp > 1u;                 /* its last block didn't come: nothing sounds */
        if (ask >> q & 1u)                                   /* (the pad's sound was taken off or replaced) */
            t->drop = 1;
        if (want && !have) {                                 /* switched on: if the pad sounds, its next block fades it in */
            t->f = t->a = t->pp = t->live = t->drop = 0;
            t->fresh = 1;
            t->cut_for = t->send_for = -1.0f;
            t->gs = 0.0f;
            t->stamp = now - 1u;
        } else if (gap) {                                    /* (the pad was emptied, a project loaded ...) */
            if (pool && PD_RINGS(pool, q))
                pd_drop(pool, q);
            t->live = t->drop = 0;
        }
        if (want || !gap)
            marks_on(b, p, q);
        else {
            marks_off(b, p, q);
            if (pool)
                pool->line[q].lost = 0;
        }
        if (pool && pool->line[q].lost) {                    /* the page's DELAY FULL goes after a second */
            pool->line[q].lost--;
            full |= 1u << q;
        }
        /* it still rings: this block renders it with no voice too. Each pad has two engine objects, a Clip / Slicer one and
           a Sample one, called in that order: the stage takes the mark back when it has run, so the other stays asleep */
        if (t->live && !(b->set[q].input & (3u | (IN_HELD & ~IN_FADING))))
            b->set[q].input = PFX_LIVE;
    }
    if (f->full != full)
        f->full = (uint16_t)full;
}

/* has pad `set`'s stage run in this block? Input on a Clip / Slicer pad: its Clip part and its Sample part both render it */
int pfx_ran(const struct ins_set *set)
{
    const uint8_t *m = master_block_b2();
    const struct pf *f = m ? state_of(m) : 0;
    const unsigned q = (unsigned)(set - ((const struct ins_bank *)(m + INS_AT))->set);
    return f && f->snd.st[q].stamp == INS_AUDIO_BLOCKS;      /* (`set` is one of the sixteen: insert.c process) */
}

/* ... and has the pad gone on from there with two channels in the block before? (insedit.c: a live input gives it two) */
int pfx_two(const struct ins_set *set)
{
    const uint8_t *m = master_block_b2();
    const struct pf *f = m ? state_of(m) : 0;
    const unsigned q = (unsigned)(set - ((const struct ins_bank *)(m + INS_AT))->set);
    return f && INS_AUDIO_BLOCKS - f->snd.st[q].stamp == 1u && (f->snd.st[q].wide | f->snd.st[q].pp);
}

void pfx_run(const struct ins_set *set, float *l, float *r, int n)
{
    uint8_t *mem = master_block_b2();
    struct pf *f = mem ? state_of(mem) : 0;
    if (!f || n != N)
        return;
    struct ins_bank *b = (struct ins_bank *)(mem + INS_AT);
    struct pfx_bank *p = &f->snd;
    const unsigned q = (unsigned)(set - b->set);
    if (q >= 16u)
        return;
    struct pfx_state *t = &p->st[q];
    float *x = (float *)(mem + XF_AT), *wl = x, *wr = x + N;
    const uint32_t now = INS_AUDIO_BLOCKS;
    struct pd_pool *pool = p->pool;
    if (now == t->stamp)
        return;                                              /* once a block */
    if (f->p[q].need & NOTE_SRC)
        pdfx_note(p->engine, f, q);                          /* a note may have started since the tick: its own VEL, KEY .. */
    struct pfx_in v;
    const struct pfx_in *in = &v;
    values(&v, f, q);
    const int a = in->filt == FILT_ON, lf = in->filt == FILT_DELAY;
    if (now - t->stamp > 1u) {                               /* not rendered on the block before: it starts clean */
        for (int j = 0; j < 4; j++)
            t->s[j] = t->z[j] = t->p[j] = 0.0f;
        t->f = (uint8_t)lf;
        t->a = (uint8_t)a;
        if (pool && PD_RINGS(pool, q))
            pd_drop(pool, q);
        t->pp = 0;
        t->cut_for = -1.0f;
        t->mode = in->mode;
        t->gs = -1.0f;
        t->fresh = 1;
    }
    t->stamp = now;
    p->ran |= 1u << q;
    /* one channel for as long as the pad's sound is (stock's mix has one until a voice is panned or stereo): half the
       work. The first block with two makes it two until the pad has gone quiet: what is held was the same on both */
    if (t->fresh)
        t->wide = r != 0;
    else if (r && !t->wide) {
        t->wide = 1;
        if (t->pp)
            t->p[0] = t->s[2], t->p[1] = t->s[3];            /* (with one channel the right's went back in on both) */
        else
            t->s[2] = t->s[0], t->s[3] = t->s[1];
        t->z[2] = t->z[0], t->z[3] = t->z[1];
    }
    if (!r && t->wide)
        r = both(p->engine, l);
    /* the filter's numbers */
    if (in->filt && (in->cutoff != t->cut_for || in->res != t->res_for || in->mode != t->mode || t->mstep)) {
        const int first = t->cut_for < 0.0f || !(t->f | t->a);   /* (nothing of the old mode sounds) */
        t->cut_for = in->cutoff;
        t->res_for = in->res;
        if (in->mode != t->mode || first) {
            t->mode = in->mode;
            t->mstep = first ? 0 : 4;
            for (int j = 0; j < 3; j++)
                t->mix0[j] = t->mix[j];
        }
        pfx_coef(t, in);
        t->moves = 1;
        if (first)
            settle(t);
    }
    /* the delay: does it hold sound, does sound go in? */
    const float send = send_of(t, in->send);
    const int held = pool && PD_RINGS(pool, q), any = (send > 0.0f || t->gs > 0.0f) && (sounds(l, r) || (t->a && rings(t->z)));
    const int rung = t->f && (rings(t->s) || (t->pp && rings(t->p)));
    int loop = held || (any && send > 0.0f) || rung;
    if (loop && !pool) {
        pool = p->pool = pd_make();
        loop = pool != 0;
        if (!loop)
            f->full |= (uint16_t)(1u << q);                  /* (no memory: no delay) */
    }
    float to[3] = {0.0f, lf ? minf(in->fb, t->comp) : in->fb, 1.0f}, from[3] = {0.0f, 0.0f, 1.0f};
    int fade = 0, back = 0;
    uint32_t d2 = 0;
    struct pd_line *line = 0;
    if (loop) {
        line = &pool->line[q];
        const unsigned g = pd_gate(pool, q, any, send > 0.0f);
        to[0] = g & 1u ? send : 0.0f;
        if (t->gs < 0.0f)                                    /* it was silent until now: no ramp */
            t->gs = to[0];
        time_of(t, in);
        d2 = in->ping ? 2u * t->d : t->d;
        if (!held && !rung) {                                /* nothing in the line: any time, at once */
            t->gap = t->d;
            t->gap2 = d2;
            t->pp = in->ping != 0;
            for (int j = 0; j < 4; j++)
                t->s[j] = t->p[j] = 0.0f;
            t->gf = to[1];
            t->go = 1.0f;
            line->idle = 0;
            pd_time(pool, q, FRAMES(d2));
        } else if (in->ping && !t->pp) {                     /* on: both points leave from where the one was */
            t->pp = 1;
            t->gap2 = t->gap;
            if (!t->wide)
                t->s[2] = t->s[0], t->s[3] = t->s[1];
            t->p[0] = t->s[0], t->p[1] = t->s[1];
        } else if (!in->ping && t->pp && t->gap2 == t->gap) {   /* off, and the far one is back */
            back = t->f | lf;                                /* (two filters that don't ring alike: this block goes from one to the other) */
            t->pp = back != 0;
        }
        const uint32_t rest = rest_of(d2 >> GB);
        if (line->dying | t->drop)
            to[2] = 0.0f, fade = 2;
        else if (line->idle >= rest) {
            const uint32_t at = line->idle - rest;
            fade = at >= (1u << FADE_LOG) - 1u ? 2 : 1;
            to[2] = fade == 2 ? 0.0f : 1.0f - (float)(at + 1u) * (1.0f / (1 << FADE_LOG));
        }
        from[2] = t->go;                                     /* (a new sound on the way down: back up over this block) */
        fade |= from[2] != 1.0f;
        from[0] = t->gs;
        from[1] = t->gf;
        if (t->pp && !r)
            r = both(p->engine, l);                                     /* a pad of one channel is heard on two */
    } else {
        t->gs = send > 0.0f ? -1.0f : 0.0f;
        t->pp = 0;
    }
    const int still = t->a == a && t->f == lf;
    if (still && !loop) {
        if (a)
            filt(t, t->z, l, r);
    } else {
        int32_t in26[2 * N];
        uint32_t acc = 0;
        int st = t->wide && r, gl = 0;
        const int pp = t->pp, fused = still && !fade && !back && (r || !pp);
        struct span s1, s2;                                  /* the near point, the far one (one point: s1) */
        if (loop) {
            gl = t->gap != t->d || (pp && t->gap2 != d2) || (t->d & ((1u << GB) - 1u));
            uint16_t *cur = pp ? &line->mid : 0;
            if (gl) {
                word_t *reel = (word_t *)(x + 3 * N);
                t->gap = span_glide(pool, q, t->gap, t->d, &s1, reel, cur);
                if (pp && !fused) {          /* (the long way round: one after the other) */
                    span_floats(&s1, 1, wl, wr);
                    t->gap2 = span_glide(pool, q, t->gap2, d2, &s2, reel, 0);
                } else if (pp)
                    t->gap2 = span_glide(pool, q, t->gap2, d2, &s2, (word_t *)x, 0);
                pd_time(pool, q, FRAMES(pp && t->gap2 > t->gap ? t->gap2 : t->gap));
            } else {
                span_at(pool, q, t->gap >> GB, &s1, cur);
                if (pp)
                    span_at(pool, q, t->gap2 >> GB, &s2, 0);
            }
        }
        if (fused) {
            const int how = gl ? 2 : t->moves || from[0] != to[0] || from[1] != to[1];
            acc = pp ? pings[in->filt][how][st](t, l, r, &s1, &s2, in26, to[0], to[1])
                     : fuses[in->filt][how][st](t, l, r, &s1, in26, to[0], to[1]);
        } else {
            float *room = x + 3 * N, *wf = wl;
            if (loop) {                                      /* what is heard of the line, and what goes back in */
                if (!pp || !gl)
                    span_floats(&s1, gl, wl, wr);
                if (pp)
                    span_floats(&s2, gl, wf = x + 2 * N, wr);
            }
            if (!r) {                                        /* (what moves runs both channels, the second a copy) */
                r = x + 7 * N;
                for (int i = 0; i < N; i++)
                    r[i] = l[i];
            }
            if (!t->wide) {
                t->z[2] = t->z[0], t->z[3] = t->z[1];
                if (!pp)
                    t->s[2] = t->s[0], t->s[3] = t->s[1];
            }
            if (t->a != a)
                filt_x(t, t->z, l, r, a, room);
            else if (a)
                filt(t, t->z, l, r);
            if (loop) {
                float *none = x + 6 * N;
                if (t->f != lf)
                    filt_x(t, t->s, wl, wr, lf, room);
                else if (lf)
                    filt(t, t->s, wl, wr);
                if (pp && t->wide) {
                    for (int i = 0; i < N; i++)
                        none[i] = 0.0f;
                    if (t->f != lf)
                        filt_x(t, t->p, wf, none, lf, room);
                    else if (lf)
                        filt(t, t->p, wf, 0);
                }
                if (back)
                    for (int i = 0; i < N; i++) {
                        const float u = (float)(i + 1) * (1.0f / N);
                        if (t->wide)
                            wf[i] += u * (wl[i] - wf[i]);
                        else
                            wr[i] += u * (wl[i] - wr[i]);
                    }
                if (pp && !t->wide)
                    wf = wr;                                 /* (one channel: what goes back is the same on both) */
                acc = line_mix(l, r, wl, wr, wf, in26, from, to);
                st = 1;
            }
        }
        if (loop) {
            const unsigned e = scale_for(acc);
            if (e)
                keep(pd_write(pool, q), in26, e, st);
            pd_wrote(pool, q, e);
            t->gs = to[0];
            t->gf = to[1];
            t->go = to[2];
            if (fade & 2) {
                pd_drop(pool, q);
                for (int j = 0; j < 4; j++)                  /* (nor does its filter ring on) */
                    t->s[j] = t->p[j] = 0.0f;
            }
            if (back)
                t->pp = 0;
        }
    }
    if (a)
        sane(t->z);
    if (lf) {
        sane(t->s);
        sane(t->p);
    }
    t->fresh = t->drop = 0;
    t->a = (uint8_t)a;
    t->f = (uint8_t)lf;
    if (t->moves)
        settle(t);
    /* what still sounds: the line, or a filter's ringing */
    const uint8_t mark = b->set[q].input;
    b->set[q].input = (mark & 0xc3u) == PFX_LIVE ? IN_OFF : mark;
    const int line_live = pool && PD_RINGS(pool, q);
    t->live = line_live || (a && rings(t->z)) || (lf && loop && (rings(t->s) || (t->pp && rings(t->p))));   /* pfx_tick renders it with no voice meanwhile */
    if (!t->live && !a && !(in->send > 0.0f) && !by_note(&f->p[q]))
        marks_off(b, p, q);
}
