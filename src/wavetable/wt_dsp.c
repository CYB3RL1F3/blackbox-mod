/*
 * Wavetable pad mode: the engine (wt.h). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, leaf DSP: it calls
 * nothing outside this file. Also built for the Mac by host/build.sh, where host/render_wt.py renders it to WAV and
 * test_wt.py checks it.
 *
 * THE TABLES. Each frame is written as harmonic coefficients C_h (h = 1..512): the cycle is sum Re(C_h e^(i h theta)).
 * Spectral designs give an amplitude and a phase a harmonic; time-domain designs (Sync, FM, Digital) draw one cycle at
 * 2048 points and take its FFT. Every frame is then rendered at nine band limits (512, 256 .. 2 harmonics) by an inverse
 * FFT of the truncated spectrum, each 32x its top harmonic in length (2048 points at most). The length is what keeps the
 * oscillator's linear interpolation clean: its image of harmonic h folds back at (L - h) / L of the table's rate, damped
 * by sinc^2 of that, so L = 32 h puts it 60 dB under the harmonic (L = 4 h, the first cut, left Sync's 8th harmonic an
 * image at -34 dB: test_wt.py). The three widest levels stop at 2048 points (4x, 8x, 16x), so their top octave fades
 * out on a squared cosine: those levels only play notes under 176 Hz, whose top octave is above 11 kHz. A frame is normalised to the same RMS (-12 dBFS) over its full band, with its peak
 * held under full scale, so a Sweep across a table does not jump in level; the narrower levels keep the frame's gain.
 * Phases are fixed a harmonic for a whole table (zero, or a hash of table and harmonic), so two neighbouring frames are
 * in phase and morphing between them by crossfade does not cancel anything.
 *
 * THE OSCILLATOR. A 32-bit phase. The level read is the widest whose top harmonic stays under 0.47 of the sample rate at
 * the note's pitch (22.5 kHz), chosen per block. Linear interpolation along the cycle, then between the two frames either
 * side of the position. Detune runs two more oscillators either side (in the left and right outputs when there are two);
 * Unison 5 / 7 (v->oscs) four or six, at d x j / K cents (K = 2 or 3 a side, j = 1..K: the outermost pair is Unison 3's
 * own). Each count has a per-sample loop of its own (wt_loop, K a constant), the same float operations in the same order
 * as the loops of before, so every count sounds bit for bit as it did (test_wtrender.py).
 * The note's level is a quarter cosine over its Decay, worked out once a block and ramped across it, after a 2 ms
 * fade-in so a table whose cycle does not start at zero does not click.
 *
 * CPU: a sample per oscillator is four table reads and five multiply-adds; at most seven oscillators a voice (three
 * unless the pad's Unison asks for more: wt_voice.c's CPU guard charges each count its own cost). Built at -O2 on the
 * command line (build.sh: the pragma below alone leaves part of -Os in place).
 */
#include <stdint.h>
#include "wavetable/wt.h"
#include "core/j3.h"
#if defined(__arm__)
#include "fx/fxedit.h"                           /* fxedit_b2: the J3 block, for wt_fr1_boot */
#define FR1_TOUCH() wt_fr1_touch()
#else
#define FR1_TOUCH() ((void)0)                 /* (the Mac build has no FR1) */
#endif

#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")

#define PI      3.14159265358979323846
#define TWO_PI  6.28318530717958647692
#define LN2     0.69314718055994530942

static const uint16_t lvl_off[WT_LEVELS] = {0, 2048, 4096, 6144, 8192, 9216, 9728, 9984, 10112};
static const uint8_t lvl_bits[WT_LEVELS] = {11, 11, 11, 11, 10, 9, 8, 7, 6};
static const uint16_t lvl_h[WT_LEVELS] = {512, 256, 128, 64, 32, 16, 8, 4, 2};
_Static_assert(10112 + 64 == WT_FRAME_LEN, "the levels fill a frame");

/* ---- maths for drawing the tables (double, no library) ---- */

static double m_sin(double x)
{
    int32_t k = (int32_t)(x * (1.0 / TWO_PI) + (x >= 0 ? 0.5 : -0.5));
    x -= k * TWO_PI;                                  /* -pi .. pi */
    if (x > PI / 2)
        x = PI - x;
    else if (x < -PI / 2)
        x = -PI - x;
    double x2 = x * x, term = x, sum = x;
    for (int n = 1; n < 11; n++) {
        term *= -x2 / ((2 * n) * (2 * n + 1));
        sum += term;
    }
    return sum;
}

static double m_cos(double x)
{
    return m_sin(x + PI / 2);
}

static double m_exp(double x)                 /* (test_wtmemo.py runs it: m_exp or m_exp.part.0) */
{
    if (x < -700)
        return 0;
    if (x > 700)
        x = 700;
    int32_t k = (int32_t)(x * (1.0 / LN2) + (x >= 0 ? 0.5 : -0.5));
    double r = x - k * LN2, term = 1, sum = 1;
    for (int n = 1; n < 14; n++) {
        term *= r / n;
        sum += term;
    }
    union {
        double d;
        uint64_t u;
    } s;
    s.u = (uint64_t)(uint32_t)(k + 1023) << 52;
    return sum * s.d;
}

static double m_log(double x)
{
    if (x <= 0)
        return -700;
    union {
        double d;
        uint64_t u;
    } v;
    v.d = x;
    int32_t e = (int32_t)((v.u >> 52) & 0x7ffu) - 1023;
    v.u = (v.u & 0x000fffffffffffffull) | 0x3ff0000000000000ull;
    double m = v.d;
    if (m > 1.41421356237) {
        m *= 0.5;
        e++;
    }
    double z = (m - 1) / (m + 1), z2 = z * z, term = z, sum = 0;
    for (int n = 1; n < 32; n += 2) {
        sum += term / n;
        term *= z2;
    }
    return 2 * sum + e * LN2;
}

static double m_pow(double a, double b)
{
    return a <= 0 ? 0 : m_exp(b * m_log(a));
}

static double m_sqrt(double x)
{
    if (x <= 0)
        return 0;
    double r = x > 1 ? x : 1;
    for (int i = 0; i < 40; i++) {
        double n = 0.5 * (r + x / r);
        if (n == r)
            break;
        r = n;
    }
    return r;
}

/* Complex FFT in place, n a power of two; sign +1 = inverse (unscaled). */
static void fft(float *re, float *im, int n, int sign)
{
    for (int i = 1, j = 0; i < n; i++) {
        int bit = n >> 1;
        for (; j & bit; bit >>= 1)
            j ^= bit;
        j ^= bit;
        if (i < j) {
            float t = re[i];
            re[i] = re[j];
            re[j] = t;
            t = im[i];
            im[i] = im[j];
            im[j] = t;
        }
    }
    for (int len = 2; len <= n; len <<= 1) {
        double ang = sign * TWO_PI / len, wr0 = m_cos(ang), wi0 = m_sin(ang);
        for (int i = 0; i < n; i += len) {
            double wr = 1, wi = 0;
            for (int k = 0; k < len / 2; k++) {
                int a = i + k, b = a + len / 2;
                float tr = (float)(re[b] * wr - im[b] * wi), ti = (float)(re[b] * wi + im[b] * wr);
                re[b] = re[a] - tr;
                im[b] = im[a] - ti;
                re[a] += tr;
                im[a] += ti;
                double t = wr * wr0 - wi * wi0;
                wi = wr * wi0 + wi * wr0;
                wr = t;
            }
        }
    }
}

/* ---- the 20 designs ---- */

struct spec {
    float *cre, *cim;         /* C_h, h = 0..WT_HMAX */
    float *xre, *xim;         /* 2048 points, for the time-domain designs */
    int table;
};

static double rand_phase(int table, int h)
{
    uint32_t x = (uint32_t)table * 0x9e3779b1u ^ (uint32_t)h * 0x85ebca77u;
    x ^= x >> 15;
    x *= 0x2c1b3c6du;
    x ^= x >> 12;
    x *= 0x297a2d39u;
    x ^= x >> 15;
    return (x >> 8) * (TWO_PI / 16777216.0);
}

/* harmonic h at amplitude a (a sine at phase phi): C = a (sin phi - i cos phi) */
static void put(struct spec *s, int h, double a, double phi)
{
    s->cre[h] = (float)(a * m_sin(phi));
    s->cim[h] = (float)(-a * m_cos(phi));
}

static double lp(double h, double hc, double order)
{
    return 1.0 / m_sqrt(1.0 + m_pow(h / hc, 2 * order));
}

static double bump(double h, double c, double w)
{
    double d = (h - c) / w;
    return 1.0 / (1.0 + d * d);
}

static double clamp01(double x)
{
    return x < 0 ? 0 : x > 1 ? 1 : x;
}

/* one cycle drawn in time, 2048 points -> its harmonics */
static void from_time(struct spec *s)
{
    for (int n = 0; n < 2048; n++)
        s->xim[n] = 0;
    fft(s->xre, s->xim, 2048, -1);
    for (int h = 1; h <= WT_HMAX; h++) {
        s->cre[h] = s->xre[h] * (2.0f / 2048);
        s->cim[h] = s->xim[h] * (2.0f / 2048);
    }
}

static double frac(double x)
{
    return x - (int32_t)x;
}

/* the vowels the Choir table travels through: F1, F2, F3 in Hz (A, E, I, O, U) */
static const float vowels[5][3] = {{800, 1150, 2900}, {400, 1600, 2700}, {300, 2100, 2900}, {450, 800, 2830}, {325, 700, 2530}};
/* Organ: drawbar settings at the start, middle and end of the table, on harmonics 1 2 3 4 5 6 8 10 12 16 */
static const uint8_t organ_h[10] = {1, 2, 3, 4, 5, 6, 8, 10, 12, 16};
static const float organ_set[3][10] = {
    {1.0f, 0.6f, 0, 0.3f, 0, 0, 0.1f, 0, 0, 0},
    {1.0f, 0.8f, 0.6f, 0.6f, 0.2f, 0.4f, 0.4f, 0, 0, 0},
    {1.0f, 1.0f, 0.8f, 0.9f, 0.5f, 0.7f, 0.8f, 0.4f, 0.5f, 0.5f},
};

/* The designs drawn in time (Sync, FM, Digital) leave their cycle in xre: from_time takes its harmonics after */
static int in_time(int table)
{
    return table == 7 || table == 8 || table == 18;
}

static void design(struct spec *s, double t)
{
    int tb = s->table;
    for (int h = 0; h <= WT_HMAX; h++)
        s->cre[h] = s->cim[h] = 0;
    switch (tb) {
    case 0:                                           /* Analog: saw -> square */
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, (h & 1 ? 1.0 : 1.0 - t) / h, 0);
        break;
    case 1: {                                         /* Warm: a saw opening from dark to bright */
        double hc = 1.5 * m_pow(40, t);
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, lp(h, hc, 2) / h, 0);
        break;
    }
    case 2: {                                         /* Strings: ensemble saw, a body resonance moving up */
        double hc = 6 * m_pow(12, t);
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, lp(h, hc, 1.5) * (1 + 1.2 * bump(h, 4 + 8 * t, 2.5)) / h, rand_phase(tb, h));
        break;
    }
    case 3: {                                         /* Choir: A, E, I, O, U on a voice at 140 Hz */
        double x = t * 4;
        int v = (int)x;
        if (v > 3)
            v = 3;
        double f = x - v, fq[3];
        for (int k = 0; k < 3; k++)
            fq[k] = (vowels[v][k] + (vowels[v + 1][k] - vowels[v][k]) * f) / 140.0;
        for (int h = 1; h <= WT_HMAX; h++) {
            double a = bump(h, fq[0], 0.9) + 0.7 * bump(h, fq[1], 1.2) + 0.35 * bump(h, fq[2], 1.6) + 0.02;
            put(s, h, a / m_pow(h, 0.8), rand_phase(tb, h));
        }
        break;
    }
    case 4:                                           /* Glass: partials on the squares, brightening */
        for (int n = 1; n * n <= WT_HMAX; n++)
            put(s, n * n, lp(n * n, 120, 1.5) / m_pow(n, 1.8 - 1.0 * t), 0);
        break;
    case 5: {                                         /* Organ: three drawbar settings */
        double x = t * 2;
        int k = x >= 1 ? 1 : 0;
        double f = x - k;
        for (int i = 0; i < 10; i++)
            put(s, organ_h[i], organ_set[k][i] + (organ_set[k + 1][i] - organ_set[k][i]) * f, 0);
        break;
    }
    case 6: {                                         /* PWM: pulse width 50 % -> 5 % */
        double d = 0.5 - 0.45 * t;
        for (int h = 1; h <= WT_HMAX; h++) {
            s->cre[h] = (float)(2.0 / (h * PI) * m_sin(PI * h * d));
            s->cim[h] = 0;
        }
        break;
    }
    case 7: {                                         /* Sync: a saw hard-synced at 1x -> 8x */
        double r = m_pow(8, t);
        for (int n = 0; n < 2048; n++)
            s->xre[n] = (float)(2 * frac(r * n / 2048.0) - 1);
        break;
    }
    case 8: {                                         /* FM: a 1:2 pair, index 0 -> 4.5 */
        double ix = 4.5 * m_pow(t, 1.3);
        for (int n = 0; n < 2048; n++) {
            double th = TWO_PI * n / 2048;
            s->xre[n] = (float)m_sin(th + ix * m_sin(2 * th));
        }
        break;
    }
    case 9:                                           /* Air: breathy, opening */
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, (h == 1 ? 1.0 : 0) + lp(h, 4 + 120 * m_pow(t, 1.5), 1) / m_pow(h, 0.6), rand_phase(tb, h));
        break;
    case 10:                                          /* Hollow: odd harmonics, opening */
        for (int h = 1; h <= WT_HMAX; h += 2)
            put(s, h, lp(h, 3 + 50 * t, 2) / h, 0);
        break;
    case 11: {                                        /* Formant: one resonance travelling up the series */
        double fc = 2 * m_pow(20, t);
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, 0.12 / h + bump(h, fc, 1.2) / m_sqrt(fc), 0);
        break;
    }
    case 12:                                          /* Bright: a saw tilting up */
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, m_pow(h, 0.5 * t) * lp(h, 200, 1) / h, rand_phase(tb, h));
        break;
    case 13: {                                        /* Additive: one harmonic after another */
        double n = 1 + 31 * t;
        for (int h = 1; h <= 33; h++)
            put(s, h, clamp01(n - h + 1) / m_pow(h, 0.7), 0);
        break;
    }
    case 14: {                                        /* Harmonic: one partial sweeping up over the fundamental */
        double k = m_pow(24, t);
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, (h == 1 ? 0.5 : 0) + bump(h, k, 0.6) + 0.05 / ((double)h * h), 0);
        break;
    }
    case 15: {                                        /* Comb: notches drifting through a saw */
        double sp = 0.02 + 0.2 * t;
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, (0.55 + 0.45 * m_cos(TWO_PI * h * sp)) / h, 0);
        break;
    }
    case 16:                                          /* Reed: odd-heavy, a nasal peak */
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, (h & 1 ? 1.0 : 0.35) * lp(h, 5 + 30 * t, 2) * (1 + 0.6 * bump(h, 9, 3)) / h, 0);
        break;
    case 17:                                          /* Brass: a saw that brightens and pushes */
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, lp(h, 2 + 30 * m_pow(t, 1.3), 1.2) * (1 + 0.8 * bump(h, 4 + 6 * t, 2)) / h, 0);
        break;
    case 18: {                                        /* Digital: a sine held in steps and levels, coarser */
        int steps = (int)(32 - 28 * t), levels = (int)(12 - 9 * t);
        for (int n = 0; n < 2048; n++) {
            int at = n * steps / 2048;
            double v = m_sin(TWO_PI * (at + 0.5) / steps) * levels;
            s->xre[n] = (float)((v >= 0 ? (int32_t)(v + 0.5) : -(int32_t)(-v + 0.5)) / (double)levels);
        }
        break;
    }
    default:                                          /* Dream: two soft resonances drifting apart */
        for (int h = 1; h <= WT_HMAX; h++)
            put(s, h, lp(h, 40, 2) * (1 + 1.5 * bump(h, 3 + 5 * t, 1.5) + 1.2 * bump(h, 10 + 14 * t, 3)) / m_pow(h, 1.2),
                rand_phase(tb, h));
        break;
    }
}

/* ---- drawing a table ---- */

/* Level k of the current frame into re[] (its length 1 << lvl_bits[k]), unscaled. */
static void render_level(const struct spec *s, float *re, float *im, int k)
{
    int len = 1 << lvl_bits[k], top = lvl_h[k];
    for (int n = 0; n < len; n++)
        re[n] = im[n] = 0;
    for (int h = 1; h <= top && h < len / 2; h++) {
        float g = 0.5f;
        if (len < 32 * top && 2 * h > top) {          /* the widest levels, under 32x: fade their top octave out */
            double c = m_cos((PI / 2) * (2.0 * h - top) / top);
            g *= (float)(c * c);
        }
        re[h] = g * s->cre[h];
        im[h] = g * s->cim[h];
        re[len - h] = g * s->cre[h];
        im[len - h] = -g * s->cim[h];
    }
    fft(re, im, len, 1);
}

/* The scratch as a frame's spectrum and its iFFT's room (the time-domain scratch doubles as the iFFT's) */
static void spec_of(struct spec *s, int table, float *work)
{
    s->cre = work;
    s->cim = work + (WT_HMAX + 1);
    s->xre = work + 2 * (WT_HMAX + 1);
    s->xim = work + 2 * (WT_HMAX + 1) + 2048;
    s->table = table;
}

/* A level's peak (its largest magnitude), carried on from `peak` */
static float level_peak(const float *re, int k, float peak)
{
    for (int n = 0, len = 1 << lvl_bits[k]; n < len; n++)
        if (re[n] > peak || -re[n] > peak)
            peak = re[n] > 0 ? re[n] : -re[n];
    return peak;
}

/* The frame's gain: its full band at -12 dBFS RMS, unless that puts a level's peak over 0.97. The ceiling holds for
   EVERY level: band-limiting a narrow shape rings over its full-band peak (Gibbs), and PWM's 16-harmonic level clipped
   when only the full band was measured (test_wt.py). */
static double frame_gain(const struct spec *s, float peak)
{
    double power = 0;
    for (int h = 1; h <= WT_HMAX; h++)
        power += 0.5 * ((double)s->cre[h] * s->cre[h] + (double)s->cim[h] * s->cim[h]);
    double gain = power > 0 ? 0.25 / m_sqrt(power) : 0;
    if (peak * gain > 0.97)
        gain = 0.97 / peak;
    return gain;
}

/* A level's samples (re[], unscaled) into the frame `out` at that gain */
static void level_out(const float *re, int k, double gain, int16_t *out)
{
    int16_t *o = out + lvl_off[k];
    for (int n = 0, len = 1 << lvl_bits[k]; n < len; n++) {
        double v = re[n] * gain * 32767.0;
        o[n] = (int16_t)(v >= 32767 ? 32767 : v <= -32767 ? -32767 : (v >= 0 ? (int32_t)(v + 0.5) : -(int32_t)(-v + 0.5)));
    }
}

/* Frame f of table `table` into dst (the whole table's base): its design, every level for the peak, every level again
   at the gain. (The cache draws the very same in pieces, wt_cache_step below.) */
void wt_generate_frame(int table, int f, int16_t *dst, float *work)
{
    struct spec s;
    spec_of(&s, table, work);
    design(&s, (double)f / (WT_FRAMES - 1));
    if (in_time(table))
        from_time(&s);
    float peak = 0;
    for (int k = 0; k < WT_LEVELS; k++) {
        render_level(&s, s.xre, s.xim, k);
        peak = level_peak(s.xre, k, peak);
    }
    double gain = frame_gain(&s, peak);
    for (int k = 0; k < WT_LEVELS; k++) {
        render_level(&s, s.xre, s.xim, k);
        level_out(s.xre, k, gain, dst + f * WT_FRAME_LEN);
    }
}

void wt_generate(int table, int16_t *dst, float *work)
{
    for (int f = 0; f < WT_FRAMES; f++)
        wt_generate_frame(table, f, dst, work);
}

/* ---- the same frame in pieces, a GUI frame's worth at a time (the cache, below) ----
 * A frame is WT_PIECES pieces: 0 its design; 1 the harmonics of a design drawn in time (from_time; nothing for the
 * others); 2..10 a level rendered and its peak taken; 11..19 a level written at the gain. Their state lives in the
 * scratch, where nothing else is kept: the spectrum (and a time design's cycle), the peak so far at cim[0] and, at cre[0]
 * (neither is a harmonic: no piece reads them), a tag naming the table, slot, frame and next piece - so a step goes on
 * from the piece the last one stopped at only in the very same scratch, for the very same frame. A scratch the caller
 * has just been given has tag 0 (wt.h); a frame left half drawn is started again from its design.
 * While frames f + 1 and f + 2 are not drawn yet (f < 6) the slot's block keeps each level as rendered for the peak
 * there (10,176 floats: exactly those two frames' room; nothing reads a slot's block before its count reaches
 * WT_FRAMES), so writing it is not a second iFFT; frames 6 and 7 render each level twice, as wt_generate_frame does.
 * The same arithmetic on the same values, in the same order: byte for byte wt_generate_frame's frame (test_wtdraw.py
 * holds all 20 tables drawn this way against the ones drawn a whole frame at a time; test_wt.py on the Mac). */
#define WT_PIECES   (2 + 2 * WT_LEVELS)
#define WT_TAG      0x57000000u
#define WT_BUDGET   1000u                 /* a step's drawing, in the costs' unit: ~1 M instructions */
typedef uint32_t tag_word __attribute__((may_alias));

/* What a piece costs, in thousands of instructions: the most it took for any table and frame (emulated, the ARM build;
   test_wtdraw.py holds every step of all 20 tables under 1 M). A design (each its own), a time design's harmonics, a
   level's iFFT and peak, a level's write (with the gain) - and its iFFT again in frames 6 and 7 */
static const uint16_t design_k[WT_TABLES] = {137, 392, 398, 331, 23, 5, 84, 31, 627, 687, 193, 179, 513, 21, 141, 213,
                                             383, 517, 353, 540};
static const uint16_t lvl_k[WT_LEVELS] = {515, 487, 474, 462, 216, 101, 48, 23, 12};
static const uint8_t out_k[WT_LEVELS] = {54, 54, 54, 54, 30, 18, 12, 9, 8};
static unsigned piece_cost(int table, int f, unsigned p)
{
    if (p < 2)
        return p == 0 ? design_k[table] : in_time(table) ? 442u : 0u;
    unsigned k = (p - 2u) % WT_LEVELS;
    return p < 2 + WT_LEVELS ? lvl_k[k] : f + 2 < WT_FRAMES ? out_k[k] : lvl_k[k] + out_k[k];
}

/* Pieces of slot s's next frame, from where its scratch says the last step stopped (`fresh`: from the start), until
   the step's budget; 1 when the frame is whole. (Nothing, should the slot have no block: wt_voice.c wt_rescue frees
   in the middle of a step only slots drawn whole, and a slot is drawn only once its count is under WT_FRAMES.) */
static int draw(volatile struct wt_cache *v, int s, float *work, int fresh)
{
    int t = v->table[s], f = v->frames[s];
    int16_t *dst = v->base[s];
    if (!dst)
        return 0;
    FR1_TOUCH();                              /* the block is written below: FR1's copies of it stale first */
    struct spec sp;
    spec_of(&sp, t, work);
    float *keep = f + 2 < WT_FRAMES ? (float *)(void *)(dst + (f + 1) * WT_FRAME_LEN) : 0;
    tag_word *tag = (tag_word *)(void *)work;
    uint32_t me = WT_TAG | (uint32_t)t << 16 | (uint32_t)s << 12 | (uint32_t)f << 8;
    unsigned p = !fresh && (*tag & ~0xffu) == me && (*tag & 0xffu) < WT_PIECES ? *tag & 0xffu : 0u, used = 0;
    double gain = -1;
    do {
        used += piece_cost(t, f, p);
        if (p < 2) {
            if (p == 0)
                design(&sp, (double)f / (WT_FRAMES - 1));   /* (cre[0], cim[0] zeroed: the peak starts at 0) */
            else if (in_time(t))
                from_time(&sp);
            continue;
        }
        int k = (int)(p - 2u) % WT_LEVELS;
        float *re = keep ? keep + lvl_off[k] : sp.xre;
        if (p < 2 + WT_LEVELS || !keep)
            render_level(&sp, re, sp.xim, k);
        if (p < 2 + WT_LEVELS) {
            sp.cim[0] = level_peak(re, k, sp.cim[0]);
            continue;
        }
        if (gain < 0)
            gain = frame_gain(&sp, sp.cim[0]);
        level_out(re, k, gain, dst + f * WT_FRAME_LEN);
    } while (++p < WT_PIECES && used + piece_cost(t, f, p) <= WT_BUDGET);
    *tag = p < WT_PIECES ? me | p : 0u;
    return p == WT_PIECES;
}

/* ---- the cache: up to WT_SLOTS tables drawn on demand (the GUI task), read by the audio task once whole ----
 * The audio task outranks the GUI task on one core, so it never sees a slot half-changed: a slot's frame count goes to
 * 0 (not ready) BEFORE it is given another table, and only a slot whose count reaches WT_FRAMES (and that has a block)
 * is handed out. A slot goes to another table only when no pad wants the one it holds (least recently wanted first).
 * Memory: a slot draws only into the block its caller gave it (base[s]). A wanted table that no slot holds takes a slot
 * whose block holds nothing anyone wants; only when there is none does a slot without a block ask for one
 * (WT_STEP_BLOCK + s), so blocks are reused before more memory is asked for. */
#define WT_CACHE_MAGIC 0x43545733u        /* "3WTC" */

int wt_cache_step(struct wt_cache *c, float *work, uint32_t want)
{
    volatile struct wt_cache *v = c;
    if (v->magic != WT_CACHE_MAGIC) {
        for (int s = 0; s < WT_SLOTS; s++) {
            v->frames[s] = 0;
            v->table[s] = -1;
            v->used[s] = 0;
            v->base[s] = 0;
        }
        v->clock = 0;
        v->magic = WT_CACHE_MAGIC;
    }
    v->clock++;
    for (int s = 0; s < WT_SLOTS; s++)
        if (v->table[s] >= 0 && (want >> v->table[s] & 1u))
            v->used[s] = v->clock;
    for (int s = 0; s < WT_SLOTS; s++) {                  /* a wanted table being drawn: its next pieces, and that is
                                                             all */
        int t = v->table[s];
        if (t < 0 || !(want >> t & 1u) || v->frames[s] >= WT_FRAMES || !v->base[s])
            continue;
        if (!work)
            return WT_STEP_WORK;
        if (draw(v, s, work, 0))
            v->frames[s]++;
        return WT_STEP_DREW;
    }
    for (uint32_t left = want & ((1u << WT_TABLES) - 1u); left; left &= left - 1u) {   /* each wanted table, lowest first */
        int t = __builtin_ctz(left), s = 0;
        while (s < WT_SLOTS && v->table[s] != t)
            s++;
        if (s < WT_SLOTS)
            continue;                                     /* held (drawn, or being drawn above) */
        int victim = -1, bare = -1;                       /* not held: a block holding nothing wanted (an empty one
                                                             first, else the least recently wanted); else a bare slot */
        for (s = 0; s < WT_SLOTS; s++) {
            if (!v->base[s]) {
                if (bare < 0)
                    bare = s;
                continue;
            }
            if (v->table[s] < 0) {
                victim = s;
                break;
            }
            if (!(want >> v->table[s] & 1u) && (victim < 0 || v->used[s] < v->used[victim]))
                victim = s;
        }
        if (victim < 0) {
            if (bare >= 0)
                return WT_STEP_BLOCK + bare;              /* the caller gives it a block (or has no room: then this
                                                             table waits, silent, as with more than WT_SLOTS) */
            continue;
        }
        v->frames[victim] = 0;                            /* not ready first, then the new table */
        __asm__ volatile("" ::: "memory");
        if (!v->base[victim])                             /* its block taken back before its count went to 0 (wt_voice.c
                                                             wt_rescue frees only slots drawn whole): nothing this step */
            return WT_STEP_DREW;
        v->table[victim] = (int8_t)t;
        v->used[victim] = v->clock;
        if (!work)
            return WT_STEP_WORK;
        if (draw(v, victim, work, 1))
            v->frames[victim]++;
        return WT_STEP_DREW;
    }
    return WT_STEP_IDLE;
}

const int16_t *wt_cache_get(const struct wt_cache *c, int table)
{
    const volatile struct wt_cache *v = c;
    if (v->magic != WT_CACHE_MAGIC)
        return 0;
    for (int s = 0; s < WT_SLOTS; s++)
        if (v->table[s] == table && v->frames[s] == WT_FRAMES)
            return v->base[s];                        /* base read AFTER the table / frames test, never before: the
                                                         screens' reads (wt_voice.c wt_table_in) depend on it */
    return 0;
}

/* the Decay list: tenths of a second, and the names the row shows */
static const uint16_t decay_ds[WT_DECAY_STEPS] = {1, 2, 3, 5, 7, 10, 15, 20, 30, 40, 50, 60, 80, 100, 120, 150, 200, 250,
                                                  300, 350, 400, 450, 500, 600};
const char *const wt_decay_names[WT_DECAY_STEPS + 1] = {"0.1s", "0.2s", "0.3s", "0.5s", "0.7s", "1s", "1.5s", "2s", "3s",
                                                        "4s", "5s", "6s", "8s", "10s", "12s", "15s", "20s", "25s", "30s",
                                                        "35s", "40s", "45s", "50s", "60s", "Hold"};
const char *const wt_wave_names[WT_TABLES + 1] = {"--", "Analog", "Warm", "Strings", "Choir", "Glass", "Organ", "PWM",
                                                  "Sync", "FM", "Air", "Hollow", "Formant", "Bright", "Additive",
                                                  "Harmonic", "Comb", "Reed", "Brass", "Digital", "Dream"};

uint32_t wt_decay_ms(unsigned step)
{
    return decay_ds[step < WT_DECAY_STEPS ? step : WT_DECAY_STEPS - 1] * 100u;
}

/* THE LEVELS KEPT (2.7): what a stereo block of wt_render_set with side oscillators (Detune 1..50) works out for the
   note's level at its two ends, level_at (t, dur) and level_at (t + m, dur) - two m_cos - kept in the J3 block (j3.h
   J3_WTMEMO, zeroed at boot; audio task only) for the note's next block, whose first end is this one's last, and for
   any other note with the same Decay at the same time (a chord's other notes; a note that trails another of its Decay
   by up to 7 blocks). An entry is {dur | m << 22, t1, a0, a1}: a block from t0 = t1 - m to t1 of a note dur long, and
   level_at's value at t0 / t1 for that dur, a pure function of them (level_at reads nothing else), so a value taken from
   an entry is bit for bit the one worked out, whenever it was kept. Only dur < 2^22 (60 s is 2,880,000) and m < 2^10
   are kept, so the first word holds both exactly; 0 (a zeroed entry) never matches, as a block that asks has dur > t1.
   Nothing empties them. Direct-mapped: an entry lives in slot ((t1 + dur) >> 7) & 7 (128-sample blocks: the next slot
   each block, each Decay its own offset). A block [t, t1] looks in slot (t1) for {dur | m << 22, t1} (both levels),
   else in slot (t) for {dur | m << 22, t} (the block before, as long: a0 = its a1, one m_cos; on the unit every block a
   note's levels are kept for is 128 samples), else works both out; what it worked out goes into slot (t1). Two probes
   at most, so a miss costs a few instructions and no number of notes makes every block miss.
   Detune 0 (no side oscillators) never asks: its block's set-up is too small to pay a miss back (no block dearer than
   without the levels kept: test_wtmemo.py).
   WT_LVM_AT is a word of patch RAM (solo.c: the gap above the heap; master.c has 0x2405ff54..57), not zeroed at boot:
   wt_voice.c's note start (wt_levels_start) writes the levels kept's address there and the key in their first word;
   lvm_find takes the address only inside SDRAM's first 63 MB, 4-aligned, with that key (the J3 block is zeroed at boot:
   a word left from an earlier boot finds no key). 0 (a rig that never starts a note through wt_voice.c): nothing is
   kept, every level worked out. */
#define WT_LVM_N 8
#define WT_LVM_AT (*(volatile uint32_t *)0x2405ff58u)
#define LVM_KEY 0x57575757u                   /* (an immediate lvm_find's cmp takes as it is) */
struct wt_lvme {
    uint32_t dm;                          /* dur | m << 22 */
    uint32_t t1;
    float a0, a1;
};
struct wt_lvm {
    uint32_t key;                         /* its own address ^ LVM_KEY once wt_levels_start has run this boot */
    uint32_t fr1;                         /* FR1_KEY once wt_fr1_boot has zeroed FR1's DTCM this boot (below) */
    uint32_t spare_[2];
    struct wt_lvme e[WT_LVM_N];           /* a block ending at t1 in e[((t1 + dur) >> 7) & 7] */
};
_Static_assert(sizeof(struct wt_lvm) <= J3_WTMEMO_BYTES, "j3.h gives the levels kept J3_WTMEMO_BYTES");
_Static_assert(WT_LVM_N == 8 && sizeof(struct wt_lvme) == 16 && __builtin_offsetof(struct wt_lvm, key) == 0 &&
                   __builtin_offsetof(struct wt_lvm, e) == 16 && __builtin_offsetof(struct wt_lvme, t1) == 4,
               "lvm_find's offsets");

void wt_levels_start(void *memo)
{
#if defined(__arm__)
    struct wt_lvm *lm = (struct wt_lvm *)memo;
    lm->key = (uint32_t)lm ^ LVM_KEY;         /* (the entries stay: each is pure in its {dur, t0, t1}) */
    WT_LVM_AT = (uint32_t)lm;
#else
    (void)memo;                               /* the Mac build keeps nothing */
#endif
}

#define LVM_BOTH 1u
#define LVM_LAST 2u
#define LVM_NEW 3u
#if defined(__arm__)
/* uint64_t lvm_find(uint32_t dur, uint32_t t, uint32_t t1): the levels kept for a block of a note from t to t1
   (t < t1 < dur, not Hold). Low word: 0 none (WT_LVM_AT not a J3 block's levels kept, see above; or dur >= 2^22 or
   t1 - t >= 2^10), else slot (t1)'s address + LVM_BOTH (it is {dm, t1}, dm = dur | (t1 - t) << 22: both levels),
   LVM_LAST (slot (t) is {dm, t}: the block's a0 is its a1; the high word is slot (t)'s address) or LVM_NEW (neither);
   render writes slot (t1) unless LVM_BOTH. The C:
       a = WT_LVM_AT; if ((a >> 20) - 0xc00 >= 0x3f || (a & 3) || lm->key != (a ^ LVM_KEY)) return 0;
       if (dur >> 22 || t1 - t >= 1024) return 0;  dm = dur | (t1 - t) << 22;
       b = &lm->e[((t1 + dur) >> 7) & 7]; if (b->t1 == t1 && b->dm == dm) return b | LVM_BOTH;
       if (t) { l = &lm->e[((t + dur) >> 7) & 7];
                if (l->t1 == t && l->dm == dm) return (uint64_t)l << 32 | b | LVM_LAST; }
       return b | LVM_NEW;
   In asm so that it uses no stack at all (r0-r3 and r12, all the caller's to lose across a call; no push):
   wt_render_set calls it from inside its own frame, the audio task's deepest point (test_audioblock.py). */
__asm__(".pushsection .text.lvm_find,\"ax\",%progbits\n\t"
        ".syntax unified\n\t.thumb\n\t.align 2\n\t.type lvm_find, %function\n\t.thumb_func\n"
        "lvm_find:\n\t"
        "movw r3, #0xff58\n\t"
        "movt r3, #0x2405\n\t"
        "ldr r3, [r3]\n\t"
        "ror r12, r3, #2\n\t"                 /* 0xc0000000 <= a < 0xc3f00000, 4-aligned: (a ror 2) - 0x30000000 below */
        "sub r12, r12, #0x30000000\n\t"       /* 0xfc0000 (a misaligned a has bit 30 or 31 set there) */
        "cmp r12, #0xfc0000\n\t"
        "bhs 9f\n\t"
        "ldr r12, [r3]\n\t"
        "eor r12, r12, r3\n\t"
        "cmp r12, #0x57575757\n\t"
        "bne 9f\n\t"
        "sub r1, r2, r1\n\t"                  /* r1: m = t1 - t */
        "orr r12, r1, r0, lsr #12\n\t"        /* m < 2^10 and dur < 2^22, or nothing kept */
        "cmp r12, #1024\n\t"
        "bhs 9f\n\t"
        "orr r0, r0, r1, lsl #22\n\t"         /* r0: dm = dur | m << 22, an entry's first word */
        "add r12, r2, r0\n\t"                 /* slot (t1) (bits 7..9 of t1 + dur): r12 = its address - 16 */
        "ubfx r12, r12, #7, #3\n\t"
        "add r12, r3, r12, lsl #4\n\t"
        "ldr r1, [r12, #20]\n\t"
        "cmp r1, r2\n\t"
        "bne 1f\n\t"
        "ldr r1, [r12, #16]\n\t"
        "cmp r1, r0\n\t"
        "bne 1f\n\t"
        "add r0, r12, #17\n\t"                /* slot (t1) | LVM_BOTH */
        "bx lr\n"
        "1:\n\t"
        "subs r1, r2, r0, lsr #22\n\t"        /* r1: t again */
        "beq 2f\n\t"                          /* t 0: no block ended there */
        "add r2, r1, r0\n\t"                  /* slot (t): r3 = its address - 16 */
        "ubfx r2, r2, #7, #3\n\t"
        "add r3, r3, r2, lsl #4\n\t"
        "ldr r2, [r3, #20]\n\t"
        "cmp r2, r1\n\t"
        "bne 2f\n\t"
        "ldr r2, [r3, #16]\n\t"
        "cmp r2, r0\n\t"
        "bne 2f\n\t"
        "add r1, r3, #16\n\t"                 /* high word: slot (t) */
        "add r0, r12, #18\n\t"                /* slot (t1) | LVM_LAST */
        "bx lr\n"
        "2:\n\t"
        "add r0, r12, #19\n\t"                /* slot (t1) | LVM_NEW */
        "bx lr\n"
        "9:\n\t"
        "movs r0, #0\n\t"
        "bx lr\n\t"
        ".size lvm_find, . - lvm_find\n\t"
        ".popsection");
uint64_t lvm_find(uint32_t dur, uint32_t t, uint32_t t1);
#else
static uint64_t lvm_find(uint32_t dur, uint32_t t, uint32_t t1)
{
    (void)dur, (void)t, (void)t1;
    return 0;                                 /* the Mac build keeps nothing */
}
#endif

/* Hold (WT_HOLD): no length (dur WT_DUR_HOLD, the level held at 1, the clock stopping at 2^31 - 1: wt_render); Sweep
   travels across 60 s, the longest Decay, which is also how long a Trigger note on Hold lasts (wt_voice.c). Any other
   step past the list is 60 s (wt_decay_ms), never Hold. */
void wt_note_on(struct wt_voice *v, unsigned decay_step, int position_pm, int sweep_pm)
{
    position_pm = position_pm < 0 ? 0 : position_pm > 1000 ? 1000 : position_pm;
    sweep_pm = sweep_pm < -1000 ? -1000 : sweep_pm > 1000 ? 1000 : sweep_pm;
    uint32_t span = wt_decay_ms(decay_step) * (WT_SR / 1000);   /* > 0 always: dpos is never inf / NaN */
    v->dur = decay_step == WT_HOLD ? WT_DUR_HOLD : span;
    v->t = 0;
    v->pos = position_pm * ((WT_FRAMES - 1) / 1000.0f);
    v->dpos = sweep_pm * ((WT_FRAMES - 1) / 1000.0f) / (float)span;
    v->phase[0] = 0;
    v->phase[1] = 0x55555555u;
    v->phase[2] = 0xaaaaaaaau;
    for (int k = 0; k < 4; k++)
        v->inner[k] = 0x33333333u * (uint32_t)(k + 1);   /* Unison 5 / 7: apart from the three and each other */
}

/* ---- the oscillator ---- */

static int level_for(float cycles)
{
    for (int k = 0; k < WT_LEVELS - 1; k++)
        if (cycles * lvl_h[k] <= 0.47f)
            return k;
    return WT_LEVELS - 1;
}

/* The phase's fraction between two of a level's samples, 24 bits of it, 0 .. 1 - 2^-24. On the unit one fixed-point
   conversion (24 fraction bits) gives it: the same value as converting the 24-bit integer and scaling it by 2^-24, both
   exact (a 24-bit integer is a float as it is, and 2^-24 only moves its exponent), so not a bit of the sound changes */
static inline float frac24(uint32_t u)
{
#if defined(__arm__)
    float x;
    __asm__("vmov %0, %1\n\tvcvt.f32.u32 %0, %0, #24" : "=t"(x) : "r"(u));
    return x;
#else
    return (float)u * (1.0f / 16777216.0f);
#endif
}

static inline float rd(const int16_t *f0, uint32_t ph, int bits, float fr)
{
    uint32_t mask = (1u << bits) - 1u, i = ph >> (32 - bits), j = (i + 1u) & mask;
    float x = frac24((ph << bits) >> 8);
    const int16_t *f1 = f0 + WT_FRAME_LEN;
    float a = f0[i] + (f0[j] - f0[i]) * x, b = f1[i] + (f1[j] - f1[i]) * x;
    return a + (b - a) * fr;
}

static float level_at(const struct wt_voice *v, uint32_t t)
{
    if (v->dur == WT_DUR_HOLD)
        return 1.0f;
    if (t >= v->dur)
        return 0;
    return (float)m_cos((PI / 2) * (double)t / (double)v->dur);
}

/* A Hold note's clock stops at 2^31 - 1 (a note held for days never wraps into its fade-in); any other note's runs to
   its end */
static inline uint32_t hold_clock(const struct wt_voice *v, uint32_t t)
{
    return v->dur == WT_DUR_HOLD && t > 0x7fffffffu ? 0x7fffffffu : t;
}

/* x stays the separately rounded value it is (no multiply-add fused across it): an empty asm the value passes through */
#if defined(__arm__)
#define WT_ROUNDED(x) __asm__("" : "+t"(x))
#elif defined(__aarch64__)
#define WT_ROUNDED(x) __asm__("" : "+w"(x))
#else
#define WT_ROUNDED(x) __asm__("" : "+x"(x))
#endif
#define WT_UNROLL _Pragma("GCC unroll 8")

/* A block of a note, worked out before its samples (render): the oscillators 0 the centre, 1..K below (K the
   outermost), K+1..2K above; K = 0 (no Detune), 1 (Unison 3), 2 (5) or 3 (7) */
struct wt_blk {
    uint32_t t;
    float pos, dpos, amp, da, gc, gs;
    uint32_t ph[7], inc[7];
    union {
        struct {
            int bits[7], off[7];
        };
#if defined(__arm__)
        struct {                                      /* 2.7, the asm loops' (wt_fast): every oscillator on one level
                                                         reads bits[0] and off[0] only, so the rest carries what the
                                                         asm takes and gives back (offsets: tools/gen_wt.py's) */
            int bits0_;
            const int16_t *f0;                        /* the frame's level: table + fi * WT_FRAME_LEN + off[0] */
            float *ol, *or_, *last;                   /* the outputs (moved on as written); out_l's last sample */
            uint32_t sh_, bt_;                        /* (spare: the asm works out 32 - bits and 1 << (32 - bits)
                                                         from bits0_ itself) */
            int off0_;
            uint32_t one_;                            /* (spare) */
            float fr;                                 /* Sweep 0: the fraction, Sweep on: (float)fi */
            union {
                float bound;                          /* Sweep on: the frame's top (up) or bottom (down) */
                const int16_t *f1;                    /* Sweep 0 after the fade-in: the second frame's level (f0 +
                                                         WT_FRAME_LEN, or an FR1 slot's copy) */
            };
            float zero;                               /* +0 */
            uint32_t ret;                             /* the asm's return address */
            const int16_t *tb;                        /* (wt_fast's) table + off[0] */
        } ak;
#endif
    };
};
#if defined(__arm__)
_Static_assert(__builtin_offsetof(struct wt_blk, ph) == 28 && __builtin_offsetof(struct wt_blk, inc) == 56 &&
                   __builtin_offsetof(struct wt_blk, bits) == 84 && __builtin_offsetof(struct wt_blk, off) == 112 &&
                   __builtin_offsetof(struct wt_blk, ak.f0) == 88 && __builtin_offsetof(struct wt_blk, ak.off0_) == 112 &&
                   __builtin_offsetof(struct wt_blk, ak.bound) == 124 && __builtin_offsetof(struct wt_blk, ak.f1) == 124 &&
                   __builtin_offsetof(struct wt_blk, ak.ret) == 132 && sizeof(struct wt_blk) == 140,
               "tools/gen_wt.py's offsets, and the C loops' layout as before");
#endif

/* The per-sample loop, one copy per shape of the call: K a constant, so each oscillator count has its own loop;
   SET writes the output (as added into a zeroed buffer, bit for bit) instead of adding to it; FIXED: no Sweep (dpos 0),
   so the frame and its interpolation are worked out once a block; SAME: every oscillator on one band-limit level (one
   shift, mask and offset). Each is the same float operations in the same order as the loop before it had: the
   oscillators summed side by side from 0, then scaled; the centre and the upper side kept as separately rounded
   products (WT_ROUNDED), as they were where each was used on both sides of an out_r branch, so the outputs are bit for
   bit the ones of before (test_wtrender.py). MONO: both sides into out_l.
   DIR (Sweep on, the stereo loops): the way pos moves this block, +1 up or -1 down (0: the frame worked out every sample,
   as before). The frame and its fraction are then worked out again only when pos leaves the frame it was found in:
   inside it (0 <= pos <= 7, so the clamp leaves it), (int)pos is that frame and pos - frame is the fraction the
   general sum gives, the very same float subtraction; pos only ever moves one way in a block, so one bound tells.
   RAMP: the note's first 96 samples' fade-in is checked every sample (0: the caller has none of them in this call). */
static inline __attribute__((always_inline)) void wt_loop(const int SET, const int K, const int FIXED, const int SAME,
                                                          const int MONO, const int DIR, const int RAMP,
                                                          struct wt_blk *b, const int16_t *table, float *out_l,
                                                          float *out_r, int m)
{
    uint32_t t = b->t, t0 = t, p[7], inc[7];
    int bits[7], off[7];
    float pos = b->pos, dpos = b->dpos, amp = b->amp, da = b->da, gc = b->gc, gs = b->gs;
    WT_UNROLL for (int o = 0; o < 2 * K + 1; o++) {
        p[o] = b->ph[o];
        inc[o] = b->inc[o];
        bits[o] = SAME ? b->bits[0] : b->bits[o];
        off[o] = SAME ? b->off[0] : b->off[o];
    }
    float frx = 0;
    const int16_t *fbx = table;
    if (FIXED) {
        float q = pos < 0 ? 0 : pos > WT_FRAMES - 1 ? (float)(WT_FRAMES - 1) : pos;
        int fi = (int)q;
        if (fi > WT_FRAMES - 2)
            fi = WT_FRAMES - 2;
        frx = q - fi;
        fbx = table + fi * WT_FRAME_LEN;
    }
    float lo = __builtin_inff(), hi = -__builtin_inff(), ffi = 0;  /* DIR: the frame pos is in (none yet) */
    for (int i = 0; i < m; i++, t++) {
        float fr = frx, e = amp;
        const int16_t *fb = fbx;
        if (!FIXED) {
            if (DIR && (DIR > 0 ? pos < hi : pos >= lo)) {
                fr = pos - ffi;                       /* still in the frame of before: q = pos, fi its frame */
            } else {
                float q = pos < 0 ? 0 : pos > WT_FRAMES - 1 ? (float)(WT_FRAMES - 1) : pos;
                int fi = (int)q;
                if (fi > WT_FRAMES - 2)
                    fi = WT_FRAMES - 2;
                fr = q - fi;
                fb = table + fi * WT_FRAME_LEN;
                if (DIR) {
                    fbx = fb;
                    ffi = (float)fi;
                    if (q == pos) {                   /* inside the table: [fi, fi + 1), the last frame [6, 7] */
                        lo = ffi;
                        hi = fi < WT_FRAMES - 2 ? ffi + 1.0f : 7.0000005f;   /* (the float after 7) */
                    } else {                          /* clamped (a parked Sweep): worked out every sample */
                        lo = __builtin_inff();
                        hi = -__builtin_inff();
                    }
                }
            }
        }
        if (RAMP && t < 96u)
            e *= t * (1.0f / 96.0f);
        float c = rd(fb + off[0], p[0], bits[0], fr) * gc, lo = 0, hi = 0;
        if (K == 1) {
            lo = rd(fb + off[1], p[1], bits[1], fr) * gs;
            hi = rd(fb + off[2], p[2], bits[2], fr) * gs;
        } else if (K > 1) {
            WT_UNROLL for (int o = 1; o <= K; o++) {
                lo += rd(fb + off[o], p[o], bits[o], fr);
                hi += rd(fb + off[o + K], p[o + K], bits[o + K], fr);
            }
            lo *= gs;
            hi *= gs;
        }
        WT_ROUNDED(c);
        if (K)
            WT_ROUNDED(hi);
        WT_UNROLL for (int o = 0; o < 2 * K + 1; o++)
            p[o] += inc[o];
        if (!K) {
            float y = e * c;
            if (!SET)
                WT_ROUNDED(y);                        /* (one product for both outputs, as before) */
            out_l[i] = (SET ? 0.0f : out_l[i]) + y;
            if (!MONO)
                out_r[i] = (SET ? 0.0f : out_r[i]) + y;
        } else if (MONO) {
            out_l[i] = (SET ? 0.0f : out_l[i]) + e * (c + lo + hi);
        } else {
            out_l[i] = (SET ? 0.0f : out_l[i]) + e * (c + lo);
            out_r[i] = (SET ? 0.0f : out_r[i]) + e * (c + hi);
        }
        amp += da;
        if (!FIXED)
            pos += dpos;
    }
    b->t = RAMP ? t : t0 + (uint32_t)m;
    b->pos = pos;
    b->amp = amp;
    WT_UNROLL for (int o = 0; o < 2 * K + 1; o++)
        b->ph[o] = p[o];
}

#if defined(__arm__)
/* 2.7: after the fade-in, the stereo SET loops with every oscillator on one level (or one oscillator) run as asm
   (wt_kern.inc, generated by tools/gen_wt.py): per sample the float operations of wt_loop with the same operands,
   each value's in its own order, so the outputs are bit for bit the C loop's (test_wtasm.py, test_wtrender.py). They
   take the struct wt_blk in r0 and use no stack at all (no push, nothing sp-relative: test_wtasm.py): the call below
   tells the compiler every other register is lost, so its frame (wt_render_set's, which already saves them all on
   entry) is the deepest the audio task's stack goes, as before (test_audioblock.py).
   WT_FR0 1 (2.7) adds the Sweep 0 loops that read one frame when the fraction is exactly 0 (a fresh pad's Position
   0): a + (b - a) * 0 is a, as a, an integer plus a multiple of 2^-24, is never -0 and never denormal ((b - a) * +-0
   is a zero, and a + a zero is a; +0 + -0 is +0), and that loop reads frame 0's level from the struct, as the FIXED
   loop does: an FR1 slot's copy when fr1_find found one, else the table's. The R loops are the same for a note's
   first 96 samples (its fade-in, wt_loop's RAMP: e *= t * (1 / 96)); they read the struct's t and write it back moved
   on. The FIXED / FR0 choice is one compare and branch before the call; the loops' prologues, list-scheduled with
   their first sample (tools/gen_wt.py), work out 32 - bits and 1 << (32 - bits) from bits0_ themselves, so no
   Sweep 0 block costs more than with WT_FR0 0. With WT_FR0 0 the FIXED loops alone (test_wtasm.py checks both). */
#ifndef WT_FR0
#define WT_FR0 1
#endif
#include "wavetable/wt_kern.inc"
typedef void (*wt_ak_fn)(struct wt_blk *);
static const wt_ak_fn wt_ak_fns[4][8] = {        /* [K][Sweep 0, Sweep 0 + fraction 0, up, down; the same in the fade-in] */
#if WT_FR0
    {wt_k0_fixed, wt_k0_fr0, wt_k0_up, wt_k0_down, wt_k0_rfixed, wt_k0_rfr0, wt_k0_rup, wt_k0_rdown},
    {wt_k1_fixed, wt_k1_fr0, wt_k1_up, wt_k1_down, wt_k1_rfixed, wt_k1_rfr0, wt_k1_rup, wt_k1_rdown},
    {wt_k2_fixed, wt_k2_fr0, wt_k2_up, wt_k2_down, wt_k2_rfixed, wt_k2_rfr0, wt_k2_rup, wt_k2_rdown},
    {wt_k3_fixed, wt_k3_fr0, wt_k3_up, wt_k3_down, wt_k3_rfixed, wt_k3_rfr0, wt_k3_rup, wt_k3_rdown}};
#else
    {wt_k0_fixed, wt_k0_fixed, wt_k0_up, wt_k0_down, wt_k0_rfixed, wt_k0_rfixed, wt_k0_rup, wt_k0_rdown},
    {wt_k1_fixed, wt_k1_fixed, wt_k1_up, wt_k1_down, wt_k1_rfixed, wt_k1_rfixed, wt_k1_rup, wt_k1_rdown},
    {wt_k2_fixed, wt_k2_fixed, wt_k2_up, wt_k2_down, wt_k2_rfixed, wt_k2_rfixed, wt_k2_rup, wt_k2_rdown},
    {wt_k3_fixed, wt_k3_fixed, wt_k3_up, wt_k3_down, wt_k3_rfixed, wt_k3_rfixed, wt_k3_rup, wt_k3_rdown}};
#endif

/* b goes in r0 and comes back in r0 (no loop writes r0: test_wtasm.py), so the caller keeps nothing across the call */
static inline __attribute__((always_inline)) struct wt_blk *wt_ak_call(int k, int v, struct wt_blk *b)
{
    register struct wt_blk *r0 __asm__("r0") = b;
    register wt_ak_fn r1 __asm__("r1") = wt_ak_fns[k][v];
    __asm__ volatile("blx %1"
                     : "+r"(r0), "+r"(r1)
                     :
                     : "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11", "r12", "lr", "s0", "s1", "s2",
                       "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "s12", "s13", "s14", "s15", "s16", "s17",
                       "s18", "s19", "s20", "s21", "s22", "s23", "s24", "s25", "s26", "s27", "s28", "s29", "s30", "s31",
                       "cc", "memory");
    return r0;
}

/* FR1 (2.7): Sweep 0, after the fade-in, every oscillator on one level (or Detune 0), stereo SET - a note whose frame
   pair and level stay put block after block - reads that pair from a copy in DTCM (the core's zero-wait RAM, no cache
   line to fill) instead of from its table (SDRAM, or wt_voice.c's D2 copy): the same int16 values, [frame fi's
   level][frame fi + 1's level], 4 << bits bytes, read by the same asm loop (wt_kK_fixed: f0 the slot, f1 the slot + its
   level's length, from the struct), so every operation and its operands are the table path's, bit for bit, flags
   included.
    - The arena: DTCM [FR1_LO, FR1_END), above stock's pool (0xea30 once the boot is over: every caller of FUN_080443a8
      is in main's construction or the app's init) and below the reverb's line (fx2_room.c RVF_DTCM): a header and
      FR1_N slots (two of 8 KB: any level; 4 KB: level 4 and up; 2 KB: level 5 and up). Stock never writes it, so
      wt_fr1_boot (the app being built, in main, before the scheduler: chopmode_b2.c chop_rows_register) zeroes it
      with whole 64-bit words, reads it back, and only then sets struct wt_lvm fr1 (in the J3 block, zeroed at every
      boot): every lookup first finds the J3 block's levels kept through WT_LVM_AT as lvm_find does (this boot's note
      start wrote it) and that word: nothing reads DTCM in a boot whose arena was not zeroed (or in a rig without it).
    - A slot is keyed by its level's address in the table (f0) and read only while its gen is the header's. gen moves
      (wt_fr1_touch, atomically: GUI and disk tasks) before any write to table memory: a frame drawn (wt_cache_step's
      draw), a D2 copy step (wt_voice.c d2_step), the blocks taken out of the cache (take_out: wt_fileop, wt_rescue).
    - The audio task only looks up: a key that misses, with a slot free for it this block (no note read it for FR1_IDLE
      blocks, or empty, or stale), is asked for (one request at a time: its key written last); a key of wt_voice.c's D2
      copy only while no SDRAM-held key missed with a slot free for it (a line costs more from SDRAM). The copy is
      made by the disk task (wt_fr1_step, from wt_voice.c live_scan, once an audio block): the slot unpublished first
      (key 0), the pair copied, and published (key last) only if gen has not moved since the request; the audio task
      outranks the disk task, so a block never sees a slot half made, and a copy costs the audio task nothing. While
      more keys sound than slots hold, the slots keep theirs (none changes hands while its key is read) and the rest
      play from the table: no thrash.
   Without bank 2 none of this exists; with it and no wt_fr1_boot this boot (a rig), the table path as before. */
#define FR1_LO 0x2000ec00u                    /* the header (1 KB), then the slots */
#define FR1_END 0x20014800u                   /* fx2_room.c RVF_DTCM: the reverb's line from here */
#define FR1_N 4
#define FR1_KEY 0x31313131u                   /* struct wt_lvm fr1 once the arena is zeroed (an immediate cmp takes) */
#define FR1_IDLE 16u                          /* blocks without a note reading a slot before a copy may take it */
#define FR1_BLOCKS (*(volatile uint32_t *)0x2400a58cu)   /* the engine's block count: +1 every audio block */
struct fr1_slot {
    volatile uint32_t key;                    /* the level's address in the table (f0); 0 none */
    uint32_t gen;                             /* the header's gen it was copied under */
    const int16_t *f1;                        /* its second frame's copy */
    volatile uint32_t used;                   /* FR1_BLOCKS when a note last read it */
};
struct fr1_hdr {
    volatile uint32_t gen;                    /* moved before any write to table memory (wt_fr1_touch) */
    uint32_t blk;                             /* FR1_BLOCKS at the audio task's last lookup */
    uint32_t vcap;                            /* this block: the biggest slot a copy may take (0 none) */
    volatile uint32_t rkey;                   /* the request (audio task -> disk task): a key, 0 none; written last */
    uint32_t rbits, rgen;                     /* ... its level's bits, the gen it was asked under */
    uint32_t sdm;                             /* FR1_BLOCKS when an SDRAM-held key last missed, a slot free for it */
    uint32_t spare_[6];
    struct fr1_slot s[FR1_N];
};
#define FR1_H ((struct fr1_hdr *)FR1_LO)
static const uint32_t fr1_at[FR1_N] = {0x20010800u, 0x20012800u, 0x2000f800u, 0x2000f000u};
static const uint32_t fr1_cap[FR1_N] = {0x2000u, 0x2000u, 0x1000u, 0x800u};
_Static_assert(sizeof(struct fr1_hdr) <= 0x400u && __builtin_offsetof(struct fr1_hdr, s) == 52 &&
                   FR1_LO >= 0x20000000u + 0xea30u && FR1_LO + 0x400u <= 0x2000f000u &&
                   0x2000f000u + 0x800u == 0x2000f800u && 0x2000f800u + 0x1000u == 0x20010800u &&
                   0x20010800u + 0x2000u == 0x20012800u && 0x20012800u + 0x2000u == FR1_END,
               "FR1's header and slots tile [FR1_LO, FR1_END), above stock's DTCM pool");

/* this boot's arena zeroed (see above): the J3 block's levels kept found as lvm_find finds them, and its fr1 word */
static inline __attribute__((always_inline)) int fr1_live(void)
{
    uint32_t a = WT_LVM_AT;
    if (a - 0xc0000000u >= 0x3f00000u)                 /* 0xc0000000 <= a < 0xc3f00000: SDRAM */
        return 0;
    return ((const volatile struct wt_lvm *)a)->fr1 == FR1_KEY;
}

/* slot q may be taken by a copy at block now: empty, stale, or no note read it for FR1_IDLE blocks */
static inline __attribute__((always_inline)) int fr1_free(const struct fr1_hdr *H, int q, uint32_t g, uint32_t now)
{
    return !H->s[q].key || H->s[q].gen != g || now - H->s[q].used >= FR1_IDLE;
}

/* a block's first lookup: the biggest slot a copy may take this block */
static __attribute__((noinline)) void fr1_block(struct fr1_hdr *H, uint32_t now)
{
    uint32_t g = H->gen, vcap = 0;
    H->blk = now;
    for (int q = 0; q < FR1_N; q++)
        if (fr1_free(H, q, g, now) && fr1_cap[q] > vcap)
            vcap = fr1_cap[q];
    H->vcap = vcap;
}

/* wt_fast, Sweep 0 after the fade-in: the slot holding f0's pair (b's f0 / f1 pointed at it), else the table's (as
   set), and a key that missed asked for when a slot is free for it */
static inline __attribute__((always_inline)) void fr1_find(struct wt_blk *b, const int16_t *f0, uint32_t bits)
{
    if (!fr1_live())
        return;
    struct fr1_hdr *H = FR1_H;
    uint32_t key = (uint32_t)f0, now = FR1_BLOCKS;
    if (now != H->blk)
        fr1_block(H, now);
    uint32_t g = H->gen;
    WT_UNROLL for (int q = 0; q < FR1_N; q++)
        if (H->s[q].key == key) {
            if (H->s[q].gen != g)
                break;
            b->ak.f0 = (const int16_t *)fr1_at[q];
            b->ak.f1 = H->s[q].f1;
            H->s[q].used = now;
            return;
        }
    if ((4u << bits) <= H->vcap) {
        if (key >= 0xc0000000u)
            H->sdm = now;                             /* SDRAM-held keys first (a line costs more there) */
        else if (now - H->sdm <= 1u)
            return;                                   /* the D2 copy's: only while none of those wants a slot */
        if (!H->rkey) {
            H->rbits = bits;
            H->rgen = g;
            __asm__ volatile("" ::: "memory");
            H->rkey = key;
        }
    }
}

/* the disk task, once an audio block (wt_voice.c live_scan): the copy asked for, into the smallest slot free for it
   (then the least recently read), published only if gen has not moved since it was asked; the request then cleared */
void wt_fr1_step(void)
{
    if (!fr1_live())
        return;
    struct fr1_hdr *H = FR1_H;
    uint32_t key = H->rkey;
    if (!key)
        return;
    __asm__ volatile("" ::: "memory");
    uint32_t bits = H->rbits, g = H->rgen, now = FR1_BLOCKS, need = 4u << bits;
    int v = -1;
    if (g == H->gen && !(key & 3u) && bits <= 11u)
        for (int q = 0; q < FR1_N; q++)
            if (fr1_free(H, q, g, now) && fr1_cap[q] >= need &&
                (v < 0 || fr1_cap[q] < fr1_cap[v] ||
                 (fr1_cap[q] == fr1_cap[v] && now - H->s[q].used > now - H->s[v].used)))
                v = q;
    if (v >= 0) {
        struct fr1_slot *S = &H->s[v];
        S->key = 0;                                   /* unpublished first */
        __asm__ volatile("dmb" ::: "memory");
        uint32_t half = need >> 1;
        uint32_t *d = (uint32_t *)fr1_at[v];
        for (int f = 0; f < 2; f++) {
            const uint32_t *src = (const uint32_t *)(key + (uint32_t)f * 2u * WT_FRAME_LEN), *end = src + half / 4u;
            for (; src < end; src += 8, d += 8) {
                uint32_t x0 = src[0], x1 = src[1], x2 = src[2], x3 = src[3], x4 = src[4], x5 = src[5], x6 = src[6],
                         x7 = src[7];
                d[0] = x0;
                d[1] = x1;
                d[2] = x2;
                d[3] = x3;
                d[4] = x4;
                d[5] = x5;
                d[6] = x6;
                d[7] = x7;
            }
        }
        __asm__ volatile("dmb" ::: "memory");
        if (H->gen == g) {
            S->gen = g;
            S->f1 = (const int16_t *)(fr1_at[v] + half);
            S->used = now;
            __asm__ volatile("dmb" ::: "memory");
            S->key = key;
        }
    }
    __asm__ volatile("" ::: "memory");
    H->rkey = 0;
}

/* table memory about to be written (GUI / disk task): every FR1 slot and build made before it stale */
void wt_fr1_touch(void)
{
    if (fr1_live())
        __atomic_fetch_add((uint32_t *)&FR1_H->gen, 1u, __ATOMIC_SEQ_CST);
}

/* the app being built (main, before the scheduler; once a boot): FR1's arena zeroed with whole words and read back,
   then the J3 block's word that lets lookups read it */
void wt_fr1_boot(void)
{
    struct fxedit *fe = fxedit_b2();
    if (!fe)
        return;
    struct wt_lvm *lm = (struct wt_lvm *)(void *)((uint8_t *)fe - J3_FXEDIT + J3_WTMEMO);
    if (lm->fr1)
        return;
    uint32_t diff = 0;
    for (uint32_t a = FR1_LO; a < FR1_END; a += 8u)
        *(volatile uint64_t *)a = 0;
    __asm__ volatile("dsb" ::: "memory");
    for (uint32_t a = FR1_LO; a < FR1_END; a += 8u) {
        uint64_t x = *(volatile uint64_t *)a;
        diff |= (uint32_t)x | (uint32_t)(x >> 32);
    }
    if (!diff)
        lm->fr1 = FR1_KEY;
}

/* wt_set##K's SAME (or K 0) loops, RAMP 1 in the fade-in (t < 96 throughout) and 0 after it, for m >= 1 samples:
   Sweep 0 in one call (the frame and its fraction as wt_loop's FIXED part works them out); Sweep on one call a frame,
   each started at the frame pos is in (wt_loop's DIR part: the same frame, bounds and fraction) and stopped when pos
   leaves it. Outside the table (the clamp moves pos) every sample has the same frame and fraction (7: frame 6 and 1;
   0: frame 0 and +0), so the Sweep 0 loop: to the block's end past the end pos moves away from (a parked Sweep), else
   (coming into the table) for the samples whose pos is still outside, counted by pos's own steps (the C loop's
   additions, one a sample); then the asm per frame again. The asm reads and moves on b's phases, level, pos (Sweep on)
   and t (RAMP: the R loops; else t moves on here). Everything is read from b afresh and nothing of the caller's is used
   after the first call (the barrier, b back from r0, t moved on first), so no value the caller holds lives across a
   call that loses every register. */
static inline __attribute__((always_inline)) void wt_fast(const int K, const int RAMP, struct wt_blk *b,
                                                          const int16_t *table, float *out_l, float *out_r, int m)
{
    __asm__ volatile("" ::: "memory");
    if (!RAMP)
        b->t += (uint32_t)m;
    uint32_t bits = (uint32_t)b->bits[0];
    const int16_t *tb = table + b->off[0];
    float *end = out_l + m - 1;
    b->ak.ol = out_l;
    b->ak.or_ = out_r;
    b->ak.last = end;
    b->ak.zero = 0.0f;
    float pos = b->pos, dpos = b->dpos;
    if (dpos == 0.0f) {
        float q = pos < 0 ? 0 : pos > WT_FRAMES - 1 ? (float)(WT_FRAMES - 1) : pos;
        int fi = (int)q;
        if (fi > WT_FRAMES - 2)
            fi = WT_FRAMES - 2;
        const int16_t *f0 = tb + fi * WT_FRAME_LEN;
        b->ak.fr = q - fi;
        b->ak.f0 = f0;
        if (!RAMP) {                                  /* the FIXED loop takes f1 from the struct: the table's, or an
                                                         FR1 slot's with f0 */
            b->ak.f1 = f0 + WT_FRAME_LEN;
            fr1_find(b, f0, bits);
        }
        if (WT_FR0 && b->ak.fr == 0.0f)
            wt_ak_call(K, 4 * RAMP + 1, b);           /* fraction 0: the loop that reads one frame (frame 0's level
                                                         from the struct: the slot's or the table's, as set above) */
        else
            wt_ak_call(K, 4 * RAMP, b);
        return;
    }
    b->ak.tb = tb;
    int up = dpos > 0.0f;
    do {
        float q = pos < 0 ? 0 : pos > WT_FRAMES - 1 ? (float)(WT_FRAMES - 1) : pos;
        int fi = (int)q;
        if (fi > WT_FRAMES - 2)
            fi = WT_FRAMES - 2;
        if (q != pos) {                               /* outside: the Sweep 0 loop while it stays out */
            float *o = b->ak.ol, *e = b->ak.last;
            if (up ? pos > q : pos < q) {             /* past the end it moves away from: to the block's end */
                do
                    pos += dpos;
                while (o++ != e);
            } else {                                  /* coming into the table: until pos is in it */
                do
                    pos += dpos;
                while (o++ != e && (up ? pos < 0 : pos > WT_FRAMES - 1));
                b->ak.last = o - 1;
            }
            b->ak.fr = q - fi;
            b->ak.f0 = b->ak.tb + fi * WT_FRAME_LEN;
            if (!RAMP)
                b->ak.f1 = b->ak.f0 + WT_FRAME_LEN;   /* (the FIXED loop's f1: the table's) */
            b->pos = pos;
            b = wt_ak_call(K, 4 * RAMP + (b->ak.fr == 0.0f), b);
            b->ak.last = e;
        } else {
            float ffi = (float)fi;
            b->ak.fr = ffi;
            b->ak.bound = !up ? ffi : fi < WT_FRAMES - 2 ? ffi + 1.0f : 7.0000005f;
            b->ak.f0 = b->ak.tb + fi * WT_FRAME_LEN;
            b->pos = pos;
            b = wt_ak_call(K, 4 * RAMP + (up ? 2 : 3), b);
        }
        pos = b->pos;
    } while (b->ak.ol <= b->ak.last);
}

/* the SAME (or K 0) loops, in the fade-in (RAMP 1) or after it: the asm, every sample */
#define WT_SAME_LOOPS(K, RAMP, b, table, out_l, out_r, m, fixed)                                                 \
    do {                                                                                                         \
        (void)(fixed);                                /* (wt_fast tells Sweep 0 itself) */                       \
        wt_fast(K, RAMP, b, table, out_l, out_r, m);                                                             \
    } while (0)
#else
#define WT_SAME_LOOPS(K, RAMP, b, table, out_l, out_r, m, fixed)                                                 \
    do {                                                                                                         \
        if (fixed)                                                                                               \
            wt_loop(1, K, 1, 1, 0, 0, RAMP, b, table, out_l, out_r, m);                                          \
        else if (b->dpos > 0.0f)                                                                                 \
            wt_loop(1, K, 0, 1, 0, 1, RAMP, b, table, out_l, out_r, m);                                          \
        else                                                                                                     \
            wt_loop(1, K, 0, 1, 0, -1, RAMP, b, table, out_l, out_r, m);                                         \
    } while (0)
#endif

/* wt_render_set's stereo loops for K: Sweep 0 and every oscillator on one level, one level, or neither; Sweep up or
   down. A note's first 96 samples (its fade-in) go through a loop that checks it first, so the loops after it have no
   fade-in to check: the general loop for oscillators on different levels, else the very loop that follows them, with
   the check (each gives what the general loop gives: Sweep 0: pos never moves, the frame worked out each sample is the
   one worked out once; one level: each oscillator's shift, mask and offset are the same; test_wtrender.py). On the
   unit the SAME (or K 0) ones, in the fade-in and after it, are the asm (wt_fast). */
#define WT_SET_LOOPS(K)                                                                                          \
    static inline __attribute__((always_inline)) void wt_set##K(struct wt_blk *b, const int16_t *table,          \
                                                                float *out_l, float *out_r, int m, int fixed,    \
                                                                int same)                                        \
    {                                                                                                            \
        if (b->t < 96u) {                                                                                        \
            int r = (int)(96u - b->t) < m ? (int)(96u - b->t) : m;                                               \
            if (same || !K)                                                                                      \
                WT_SAME_LOOPS(K, 1, b, table, out_l, out_r, r, fixed);                                           \
            else                                                                                                 \
                wt_loop(1, K, 0, 0, 0, 0, 1, b, table, out_l, out_r, r);                                         \
            out_l += r;                                                                                          \
            out_r += r;                                                                                          \
            m -= r;                                                                                              \
        }                                                                                                        \
        if (m <= 0)                                                                                              \
            return;                                                                                              \
        if (same || !K)                                                                                          \
            WT_SAME_LOOPS(K, 0, b, table, out_l, out_r, m, fixed);                                               \
        else if (b->dpos > 0.0f)                                                                                 \
            wt_loop(1, K, 0, 0, 0, 1, 0, b, table, out_l, out_r, m);                                             \
        else                                                                                                     \
            wt_loop(1, K, 0, 0, 0, -1, 0, b, table, out_l, out_r, m);                                            \
    }
WT_SET_LOOPS(0)
WT_SET_LOOPS(1)
WT_SET_LOOPS(2)
WT_SET_LOOPS(3)

/* The sides' pitch ratios and a stereo note's gains (2.7): wt_render_set's (SET) are read on the unit from
   wt_ratio.inc (gen_wtratio.py), where they are worked out ahead for every Detune (0..50) and oscillator count, bit for
   bit what the expressions below give (test_wtmemo.py: each ratio against this image's own m_exp under Unicorn, the
   gains a block uses against the model): no m_exp and no m_sqrt a block. wt_render and wt_render_xf (a mono note, a
   crossfade: their code as before 2.7, so neither costs more) and the Mac build work them out as before. */
#if defined(__arm__)
#include "wavetable/wt_ratio.inc"
#define WT_RATIO_JK(d, j, k)                                                                                      \
    (SET ? wt_ratio[(j) == (k) ? 0 : (k) == 2 ? 1 : (j) == 1 ? 2 : 3][d]                                         \
         : m_exp((d) * (double)(j) / (k) * (LN2 / 1200)))
#define WT_RATIO_1(d) (SET ? wt_ratio[0][d] : m_exp((d) * (LN2 / 1200)))
#define WT_GAINS(out_r, k, d)                                                                                     \
    if (SET && out_r) {                                                                                          \
        b.gc = wt_gain[k][(d) < 5u ? (d) : 5u][0];                                                               \
        b.gs = wt_gain[k][(d) < 5u ? (d) : 5u][1];                                                               \
    } else
#else
#define WT_RATIO_JK(d, j, k) m_exp((d) * (double)(j) / (k) * (LN2 / 1200))
#define WT_RATIO_1(d) m_exp((d) * (LN2 / 1200))
#define WT_GAINS(out_r, k, d)
#endif

/* wt_render's one body: SET (wt_render_set) writes instead of adding. Unison 5 / 7 (v->oscs, with Detune): the centre,
   and k sides each way at d x j / k cents (j = 1..k), the lower ones in the left output, the upper ones in the right
   (both in out_l for mono), each at gs; gc and gs keep the level (the centre and the k sides of a channel:
   gc^2 + k gs^2 = 1). The outermost pair is Unison 3's two, phases phase[1] / phase[2]; the inner ones are inner[0..1]
   (below) and inner[2..3] (above). Stereo (the unit's only kind: wt_voice.c gives both channels) takes a loop made for
   its shape; mono the general one. XF (wt_render_xf, a sounding note's live change): 1 the level ramps from where it
   is to 0 across the block, 2 from 0 to where it ends; 0 (every other caller) as ever, the same code. */
static inline __attribute__((always_inline)) int render(const int SET, struct wt_voice *v, const int16_t *table,
                                                        float *out_l, float *out_r, int n, float cycles,
                                                        unsigned detune_cents, const int XF)
{
    uint32_t left = v->t < v->dur ? v->dur - v->t : 0;
    int m = left < (uint32_t)n ? (int)left : n;
    if (m <= 0)
        return 0;
    if (!table) {                                     /* its table still being drawn: silence, but the note keeps its
                                                         time, so it still ends when its Decay does */
        v->t = hold_clock(v, v->t + (uint32_t)m);
        v->pos += v->dpos * (float)m;
        return m;
    }
    if (detune_cents > 50)
        detune_cents = 50;
    float side = detune_cents ? 0.7f * (detune_cents >= 5 ? 1.0f : detune_cents / 5.0f) : 0;
    int k = !(side > 0) ? 0 : v->oscs == 7 ? 3 : v->oscs == 5 ? 2 : 1;
    struct wt_blk b;
    if (k > 1) {
        for (int o = 0; o <= 2 * k; o++) {
            int j = o > k ? o - k : o;
            double ratio = j ? WT_RATIO_JK(detune_cents, j, k) : 1;
            float c = o > k ? (float)(cycles * ratio) : (float)(cycles / ratio);
            c = c < 0 ? 0 : c > 0.49f ? 0.49f : c;
            b.inc[o] = (uint32_t)(c * 4294967296.0);
            int lv = level_for(c);
            b.bits[o] = lvl_bits[lv];
            b.off[o] = lvl_off[lv];
            b.ph[o] = !o ? v->phase[0] : j == k ? v->phase[o > k ? 2 : 1] : v->inner[(o > k ? 2 : 0) + j - 1];
        }
        WT_GAINS(out_r, k, detune_cents) {
            b.gc = (float)(1.0 / m_sqrt(1.0 + (out_r ? 1.0 : 2.0) * k * side * side));
            b.gs = side * b.gc;
        }
    } else {
        double ratio = detune_cents ? WT_RATIO_1(detune_cents) : 1;
        float cyc[3] = {cycles, (float)(cycles / ratio), (float)(cycles * ratio)};
        for (int o = 0; o < 2 * k + 1; o++) {
            float c = cyc[o] < 0 ? 0 : cyc[o] > 0.49f ? 0.49f : cyc[o];
            b.inc[o] = (uint32_t)(c * 4294967296.0);
            int lv = level_for(c);
            b.bits[o] = lvl_bits[lv];
            b.off[o] = lvl_off[lv];
        }
        for (int o = 0; o < 3; o++)
            b.ph[o] = v->phase[o];
        WT_GAINS(out_r, k, detune_cents) {
            if (out_r) {                              /* the centre and each side, so the sum keeps its level */
                b.gc = (float)(1.0 / m_sqrt(1.0 + side * side));
                b.gs = side * b.gc;
            } else {
                b.gc = (float)(1.0 / m_sqrt(1.0 + 2.0 * side * side));
                b.gs = side * b.gc;
            }
        }
    }
    float a0, a1;                                     /* wt_render_set (stereo, Detune 1..50): through the levels
                                                         kept */
    /* (the expect keeps the loops' layout as it is without the levels kept: no block dearer, test_wtmemo.py) */
    uint64_t lq = __builtin_expect(SET && k && v->dur != WT_DUR_HOLD && v->t + (uint32_t)m < v->dur, 1)
                      ? lvm_find(v->dur, v->t, v->t + (uint32_t)m) : 0;
    uint32_t q = (uint32_t)lq;
    struct wt_lvme *e = (struct wt_lvme *)(uintptr_t)(q & ~3u);
    if ((q & 3u) == LVM_BOTH) {
        a0 = e->a0;
        a1 = e->a1;
    } else {
        a0 = (q & 3u) == LVM_LAST ? ((const struct wt_lvme *)(uintptr_t)(uint32_t)(lq >> 32))->a1 : level_at(v, v->t);
        a1 = level_at(v, v->t + (uint32_t)m);
        if (q) {
            e->dm = v->dur | (uint32_t)m << 22;
            e->t1 = v->t + (uint32_t)m;
            e->a0 = a0;
            e->a1 = a1;
        }
    }
    if (XF == 1)
        a1 = 0;
    else if (XF == 2)
        a0 = 0;
    b.da = (a1 - a0) / m;
    b.amp = a0 * (1.0f / 32768.0f);
    b.da *= 1.0f / 32768.0f;
    b.t = v->t;
    b.pos = v->pos;
    b.dpos = v->dpos;
    if (!out_r) {
        if (k == 0)
            wt_loop(SET, 0, 0, 0, 1, 0, 1, &b, table, out_l, out_r, m);
        else if (k == 1)
            wt_loop(SET, 1, 0, 0, 1, 0, 1, &b, table, out_l, out_r, m);
        else if (k == 2)
            wt_loop(SET, 2, 0, 0, 1, 0, 1, &b, table, out_l, out_r, m);
        else
            wt_loop(SET, 3, 0, 0, 1, 0, 1, &b, table, out_l, out_r, m);
    } else if (!SET) {
        if (k == 0)
            wt_loop(0, 0, 0, 0, 0, 0, 1, &b, table, out_l, out_r, m);
        else if (k == 1)
            wt_loop(0, 1, 0, 0, 0, 0, 1, &b, table, out_l, out_r, m);
        else if (k == 2)
            wt_loop(0, 2, 0, 0, 0, 0, 1, &b, table, out_l, out_r, m);
        else
            wt_loop(0, 3, 0, 0, 0, 0, 1, &b, table, out_l, out_r, m);
    } else {
        int fixed = b.dpos == 0.0f, same = 1;
        for (int o = 1; o < 2 * k + 1; o++)
            same &= b.off[o] == b.off[0];
        if (k == 0)
            wt_set0(&b, table, out_l, out_r, m, fixed, same);
        else if (k == 1)
            wt_set1(&b, table, out_l, out_r, m, fixed, same);
        else if (k == 2)
            wt_set2(&b, table, out_l, out_r, m, fixed, same);
        else
            wt_set3(&b, table, out_l, out_r, m, fixed, same);
    }
    for (int o = 0; o <= 2 * k; o++) {
        int j = o > k ? o - k : o;
        if (!o)
            v->phase[0] = b.ph[o];
        else if (j == k)
            v->phase[o > k ? 2 : 1] = b.ph[o];
        else
            v->inner[(o > k ? 2 : 0) + j - 1] = b.ph[o];
    }
    float pos = b.pos;
    v->pos = pos < -1.0f ? -1.0f : pos > (float)WT_FRAMES ? (float)WT_FRAMES : pos;   /* a held note's Sweep: parked */
    v->t = hold_clock(v, b.t);
    return m;
}

int wt_render(struct wt_voice *v, const int16_t *table, float *out_l, float *out_r, int n, float cycles,
              unsigned detune_cents)
{
    return render(0, v, table, out_l, out_r, n, cycles, detune_cents, 0);
}

int wt_render_set(struct wt_voice *v, const int16_t *table, float *out_l, float *out_r, int n, float cycles,
                  unsigned detune_cents)
{
    if (!out_r) {                                     /* mono (not the unit's): wt_render into the buffer zeroed */
        for (int i = 0; i < n; i++)
            out_l[i] = 0.0f;
        return wt_render(v, table, out_l, out_r, n, cycles, detune_cents);
    }
    return render(1, v, table, out_l, out_r, n, cycles, detune_cents, 0);
}

int wt_render_xf(struct wt_voice *v, const int16_t *table, float *out_l, float *out_r, int n, float cycles,
                 unsigned detune_cents, int in)
{
    if (!out_r)                                       /* (the unit's notes are stereo; mono: no ramp) */
        return wt_render(v, table, out_l, out_r, n, cycles, detune_cents);
    return render(0, v, table, out_l, out_r, n, cycles, detune_cents, in ? 2 : 1);
}
