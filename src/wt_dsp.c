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
#include "wt.h"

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

static double m_exp(double x)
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
    for (int t = 0; t < WT_TABLES; t++) {
        if (!(want >> t & 1u))
            continue;
        int s = 0;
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
    int bits[7], off[7];
};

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

/* wt_render_set's stereo loops for K: Sweep 0 and every oscillator on one level, one level, or neither; Sweep up or
   down. A note's first 96 samples (its fade-in) go through a loop that checks it first, so the loops after it have no
   fade-in to check: the general loop for oscillators on different levels, else the very loop that follows them, with
   the check (each gives what the general loop gives: Sweep 0: pos never moves, the frame worked out each sample is the
   one worked out once; one level: each oscillator's shift, mask and offset are the same; test_wtrender.py). */
#define WT_SET_LOOPS(K)                                                                                          \
    static inline __attribute__((always_inline)) void wt_set##K(struct wt_blk *b, const int16_t *table,          \
                                                                float *out_l, float *out_r, int m, int fixed,    \
                                                                int same)                                        \
    {                                                                                                            \
        if (b->t < 96u) {                                                                                        \
            int r = (int)(96u - b->t) < m ? (int)(96u - b->t) : m;                                               \
            if (fixed && (same || !K))                                                                           \
                wt_loop(1, K, 1, 1, 0, 0, 1, b, table, out_l, out_r, r);                                         \
            else if ((same || !K) && b->dpos > 0.0f)                                                             \
                wt_loop(1, K, 0, 1, 0, 1, 1, b, table, out_l, out_r, r);                                         \
            else if (same || !K)                                                                                 \
                wt_loop(1, K, 0, 1, 0, -1, 1, b, table, out_l, out_r, r);                                        \
            else                                                                                                 \
                wt_loop(1, K, 0, 0, 0, 0, 1, b, table, out_l, out_r, r);                                         \
            out_l += r;                                                                                          \
            out_r += r;                                                                                          \
            m -= r;                                                                                              \
        }                                                                                                        \
        if (m <= 0)                                                                                              \
            return;                                                                                              \
        if (fixed && (same || !K))                                                                               \
            wt_loop(1, K, 1, 1, 0, 0, 0, b, table, out_l, out_r, m);                                             \
        else if ((same || !K) && b->dpos > 0.0f)                                                                 \
            wt_loop(1, K, 0, 1, 0, 1, 0, b, table, out_l, out_r, m);                                             \
        else if (same || !K)                                                                                     \
            wt_loop(1, K, 0, 1, 0, -1, 0, b, table, out_l, out_r, m);                                            \
        else if (b->dpos > 0.0f)                                                                                 \
            wt_loop(1, K, 0, 0, 0, 1, 0, b, table, out_l, out_r, m);                                             \
        else                                                                                                     \
            wt_loop(1, K, 0, 0, 0, -1, 0, b, table, out_l, out_r, m);                                            \
    }
WT_SET_LOOPS(0)
WT_SET_LOOPS(1)
WT_SET_LOOPS(2)
WT_SET_LOOPS(3)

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
            double ratio = j ? m_exp(detune_cents * (double)j / k * (LN2 / 1200)) : 1;
            float c = o > k ? (float)(cycles * ratio) : (float)(cycles / ratio);
            c = c < 0 ? 0 : c > 0.49f ? 0.49f : c;
            b.inc[o] = (uint32_t)(c * 4294967296.0);
            int lv = level_for(c);
            b.bits[o] = lvl_bits[lv];
            b.off[o] = lvl_off[lv];
            b.ph[o] = !o ? v->phase[0] : j == k ? v->phase[o > k ? 2 : 1] : v->inner[(o > k ? 2 : 0) + j - 1];
        }
        b.gc = (float)(1.0 / m_sqrt(1.0 + (out_r ? 1.0 : 2.0) * k * side * side));
        b.gs = side * b.gc;
    } else {
        double ratio = detune_cents ? m_exp(detune_cents * (LN2 / 1200)) : 1;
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
        if (out_r) {                                  /* the centre and each side, so the sum keeps its level */
            b.gc = (float)(1.0 / m_sqrt(1.0 + side * side));
            b.gs = side * b.gc;
        } else {
            b.gc = (float)(1.0 / m_sqrt(1.0 + 2.0 * side * side));
            b.gs = side * b.gc;
        }
    }
    float a0 = level_at(v, v->t), a1 = level_at(v, v->t + (uint32_t)m);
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
