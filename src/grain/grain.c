/*
 * A Granular pad's grain settings modulated, and seven of the mod's own (2.12, grain.h). Original 1010music Blackbox, firmware
 * 3.1.9. Flash bank 2.
 *
 * STOCK. A voice has 8 grains (gran_b2.c renders one, a block). Each reads one stretch of the sample through a window; when it is
 * over FUN_08057ab0 starts the next in its place, from the pad's fields: size, count, gap, window, pan. Grain k of a cycle is
 * k x (gap x count + size) / count frames after the first.
 * THE MARK. While a pad is in use its size has bit 30 set (gr_block, gr_find, each note's sample lookup). Stock's starts copy it to
 * the grain's length: gran_b2.c sees it there, in the test it needs anyway, and hands the grain to this file. No hook and no byte
 * in bank 1; a pad that is not in use pays nothing. Its gap is -1 (PARKED) and its count 1 meanwhile.
 * A TURN OF DENSITY writes both, as often as it is turned within a block, and stock then starts grains by itself (FUN_08059158). When the
 * gap shrinks, those that wait, which it knows by a delay over 0: ours count theirs up from below 0, so it finds none. When the count
 * grows, those that are off: `stray` puts them back, and a place at rest keeps what it knows where no start writes (+ 4, + 0x3c). The
 * first is never off.
 * OUR GRAINS. A voice's first grain is asked once a block: Density, Freeze, Scan's glide, and the grain clock: `t`, the
 * frames to the next grain. A grain is born when the clock says so, and reads its settings then, once: nothing is worked out for a
 * grain that sounds. The clock runs at the pace of now: Size or Density moved stretches what is left to wait.
 * Nothing moved: the same grains as stock's, at the same frames, the same bits.
 */
#include <stdint.h>
#include "core/j3.h"
#include "modulation/lfo.h"
#include "stepmod/stepmod.h"
#include "modulation/duckpad.h"
#include "liverec/liverec.h"
#include "midi/ccabs.h"
#include "padfx/padfx.h"

#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")
#define FN(a) ((a) | 1u)
#define U32(p, o) (*(volatile uint32_t *)((uint8_t *)(uintptr_t)(p) + (o)))
#define I32(p, o) (*(volatile int32_t *)((uint8_t *)(uintptr_t)(p) + (o)))
#define F32(p, o) (*(volatile float *)((uint8_t *)(uintptr_t)(p) + (o)))
#define fw_setting    ((int (*)(const void *store, unsigned param))FN(0x08093e9c))
#define fw_hint       ((void (*)(uint32_t src, int32_t frame))FN(0x0806375c))
#define fw_frames     ((int32_t (*)(uint32_t src))FN(0x080636f0))
#define fw_sum        ((float (*)(const void *par))FN(0x0806fb30))
#define fw_rand       ((int32_t (*)(void))FN(0x080c89d4))
#define fw_pan_l      ((float (*)(float))FN(0x08061730))
#define fw_pan_r      ((float (*)(float))FN(0x08061778))
#define fw_reader     ((void (*)(uint32_t src, float *l, float *r, int n, int at))FN(0x08063608))
#define fw_channels   ((void (*)(void *buf, float **l, float **r))FN(0x0804d9c0))
#define fw_note_hz1   ((int32_t (*)(const void *note))FN(0x0805f69c))      /* the root note's frequency, in two calls */
#define fw_note_hz2   ((float (*)(int32_t))FN(0x0805f620))
typedef void (*register_num_fn)(void *, int, int, const char *, int, int, const char *);
typedef void (*register_list_fn)(void *, int, const char *, const char *const *, int, const char *);
#define fw_register_num  ((register_num_fn)FN(0x0808c12c))
#define fw_register_list ((register_list_fn)FN(0x0808c0d8))
#define WINDOW        0x080d26acu
#define SCATTER       ((const int32_t *)0x080eb2a0u)

#define ENG_LAST_SEQ  0x12810u
#define PADS_VT       0x080d0890u
#define PAD_STEP      0x1390u
#define CELL_A        0xdc0u
#define P_MODE        0x8b
#define MODE_GRAN     3
/* a pad's Sample part */
#define A_ID          0x18u
#define A_POOL        0x24u
#define A_VOICES      0x2cu
#define A_COUNT       0x6cu
#define A_START       0xf8u
#define A_LENGTH      0x104u
#define A_ROOT        0x554u
#define A_GRAN        0x589u
#define A_GRAINS      0x58cu
#define A_SIZE        0x590u
#define A_WIN         0x594u
#define A_SCAT        0x598u
#define A_PAN         0x59cu
#define A_DENS        0x5a0u
#define A_GAP         0x5a4u
#define A_FIXED       0x5b5u
#define A_FIXED_AT    0x5b8u
/* a voice */
#define VOICE         0x540u
#define VOICES        32u
#define V_NUM         8u
#define V_SRC         0xcu
#define V_POS         0x10u
#define V_FWD         0x24u
#define V_ENV         0x50u
#define V_VEL         0x88u
#define V_KEY         0x90u
#define V_GRAINS      0x13cu
#define V_RATE        0x140u
#define V_SPEED       0x2bcu
#define V_SPEED_HI    0x2e8u
#define V_LFO1_VALUE  0x524u
#define V_FROM        0x528u
#define V_WHEN        0x530u
#define SPEED_TOP     2.0f

#define MARK          0x40000000u          /* in the pad's size, and so in a grain stock has just started */
#define OURS          0x20000000u          /* in a grain's length: ours. gran_b2.c GR_MARK: this and up */
#define LENGTH        0x000fffffu
#define PARKED        (-1)                 /* in the pad's gap: the two are ours; a turn of Density writes both */

typedef struct {                           /* a grain, 0x40 bytes: gran_b2.c. What stock keeps at + 0x10 .. 0x1f only its starts read: ours */
    uint8_t on, next;                      /* next: another follows it, `wait` frames after its end, `size` long */
    uint16_t idx;
    int32_t from;                          /* the playhead when this place was last free, .. */
    int64_t pos;
    float gl, gr;                          /* its two gains, level and pan */
    int32_t wait, size;
    float phase, rate;
    int32_t delay, left, wpos;             /* delay: ours, minus the frames it still waits (A TURN OF DENSITY) */
    uint32_t wlen;
    float pan;
    int32_t when;                          /* .. and that block's first frame */
} grain;
_Static_assert(sizeof(grain) == 0x40, "stock's grain");

uint8_t *j3_block_b2(void);
uint8_t *master_block_b2(void);
const void *pf_global(const uint8_t *engine, const uint8_t *B, unsigned code);
const void *seqsrc_state(unsigned p, unsigned target, unsigned slot, unsigned code);       /* seqsrc.c (code 0: given back) */
void fxs_lfo_gone(const uint8_t *j3, struct lfo_state *ls, unsigned p, unsigned gone);
void mix4(const float *inl, const float *inr, float *outl, float *outr, float gl, float gr, uint32_t frac, uint32_t index, uint32_t sfrac,
          uint32_t step, int n);
float *rs2(const float *srcl, const float *srcr, float *outl, float *outr, float rate, float ph, int end, int n, int *at, float *phase);

/* ---- settings ---- */
const char *const gr_xml[GR_N] = {0, 0, 0, 0, 0, "grainfreeze", "grainscan", "grainpitchrnd", "grainlevelrnd", "grainspacernd",
                                  "grainscanglide", "grainpitchmode"};
static const char *const gr_label[GR_N] = {0, 0, 0, 0, 0, "Freeze:", "Scan:", "PitchRnd:", "LevelRnd:", "SpaceRnd:", "Glide:", "Scale:"};
static const char *const gr_modes[GR_MODES] = {"Free", "Semi", "Octave", "Fifths", "Major", "Minor", "Penta", "Shimmer"};
void gr_register(void *t)
{
    for (unsigned k = GR_OWN; k < GR_MODE; k++)
        fw_register_num(t, gr_ids[k], 8, gr_label[k], 0, 1000, gr_xml[k]);
    fw_register_list(t, gr_ids[GR_MODE], gr_label[GR_MODE], gr_modes, GR_MODES, gr_xml[GR_MODE]);
}

void gr_init(struct pf *f)
{
    for (unsigned p = 0; p < 16u; p++)
        for (unsigned k = 0; k < GR_N; k++) {
            struct pf_par *o = &f->gr.p[p].par[k];
            o->e[0].src = &f->gr.p[p].base[k];
            o->e[0].amt = 1.0f;
            o->n = 1;
            o->hi = k == GR_MODE ? (float)(GR_MODES - 1) : 1.0f;
        }
    f->gr.rng = 1u;
}

/* ---- GUI: pad p's knobs and slots (its store has changed) ---- */
struct mslot { int32_t amount; uint16_t src, dest; int16_t slot; uint16_t _r; };
/* its store has a setting of ours or a slot on one of the twelve, whatever its Mode (padfx.c look: its shape has changed) */
int gr_has(const uint8_t *st)
{
    const struct mslot *m = *(const struct mslot *const *)(st + 0x10u);
    for (unsigned i = 0, n = m ? *(const volatile uint16_t *)(st + 0x14u) : 0u; i < n && i < 12u; i++)
        if (gr_index(m[i].dest) >= 0)
            return 1;
    const uint8_t *e = *(const uint8_t *const *)(st + 4u);
    for (unsigned n = *(const volatile uint16_t *)(st + 10u); n; n--, e += 8)
        if (gr_ours(*(const uint16_t *)e))
            return 1;
    return 0;
}
int gr_read(struct pf *f, uint8_t *j, unsigned p, const uint8_t *st)
{
    struct gr *r = &f->gr;
    struct gr_pad *d = &r->p[p];
    const unsigned bit = 1u << p;
    const struct mslot *m = *(const struct mslot *const *)(st + 0x10u);
    const unsigned n = m ? *(const volatile uint16_t *)(st + 0x14u) : 0u;
    struct pf_mail t[12];
    unsigned q = 0, any = 0, live = 0;
    uint32_t sig = 1;
    if (fw_setting(st, P_MODE) != MODE_GRAN)
        any = 1;                                             /* (left in its store: a turn of Mode brings it back) */
    else {
        for (unsigned i = 0; i < n && i < 12u; i++) {
            const int k = gr_index(m[i].dest);
            if (k < 0)
                continue;
            any = 1;
            if ((uint16_t)m[i].slot > 2u || !m[i].src ||
                (((m[i].src & 0x8000u) || (m[i].src | 1u) == 0x1du) && cca_moves(st, m[i].dest, m[i].src)))
                continue;
            t[q].code = m[i].src;
            t[q].k = (uint8_t)k;
            t[q].slot = (uint8_t)m[i].slot;
            t[q].amt = m[i].amount;
            sig = (sig ^ (uint32_t)m[i].amount ^ (uint32_t)m[i].src << 12 ^ (uint32_t)k << 27 ^ (uint32_t)m[i].slot << 9) * 0x01000193u;
            q++;
        }
        float to[GR_N];
        for (unsigned k = 0; k < GR_N; k++)
            to[k] = 0.0f;                                    /* (= {0} would call memset, which is bank 1's) */
        const uint32_t *e = *(const uint32_t *const *)(st + 4u);
        for (unsigned left = *(const volatile uint16_t *)(st + 10u); left; left--) {        /* one pass, padfx.c read_pad's five instructions an entry */
            unsigned id, x;
            __asm__("1: ldrh  %0, [%1], #8\n\t"
                    "rors  %2, %4, %0\n\t"
                    "bmi   2f\n\t"
                    "subs  %3, %3, #1\n\t"
                    "bne   1b\n"
                    "2:"
                    : "=&r"(id), "+r"(e), "=&r"(x), "+r"(left)
                    : "r"(GIDS), "m"(*(const uint32_t (*)[])e)
                    : "cc");
            if (!left)
                break;
            const int k = gr_index(id);
            if (k < 0)
                continue;
            int v = (int32_t)e[-1], hi = k == GR_MODE ? GR_MODES - 1 : 1000;
            v = v < 0 ? 0 : v > hi ? hi : v;
            to[k] = k == GR_MODE ? (float)v : (float)v * 0.001f;
            if (k >= GR_OWN && v) {
                any = 1;
                live |= k != GR_MODE && k != GR_GLIDE;       /* (these two say nothing alone) */
            }
        }
        for (unsigned k = 0; k < GR_N; k++)
            *(volatile float *)&d->base[k].v = to[k];
    }
    r->used = (uint16_t)(live || q ? r->used | bit : r->used & ~bit);
    if (live || q)
        pf_open(j, PF_GRN);
    if (sig == d->sig || (!d->sig && !q)) {
        d->sig = sig;
        return (int)any;
    }
    if (__atomic_load_n(&r->req, __ATOMIC_ACQUIRE) & bit) {
        f->seen[p].word = 0;
        return 1;
    }
    *(volatile uint8_t *)&d->nmail = PF_BUSY;
    __asm__ volatile("" ::: "memory");
    for (unsigned i = 0; i < q; i++)
        d->mail[i] = t[i];
    __asm__ volatile("" ::: "memory");
    *(volatile uint8_t *)&d->nmail = (uint8_t)q;
    d->sig = sig;
    __atomic_fetch_or(&r->req, bit, __ATOMIC_SEQ_CST);
    pf_open(j, PF_GRN);
    return (int)any;
}

/* ---- audio: a setting's value ---- */
enum { L_VEL, L_KEY, L_LFO, L_ENV };
/* the note's own four, of voice v: before a setting in d->note is worked out */
static void lat(struct gr_pad *d, const uint8_t *v)
{
    d->lat[L_VEL].v = F32(v, V_VEL);
    d->lat[L_KEY].v = F32(v, V_KEY);
    d->lat[L_LFO].v = F32(v, V_LFO1_VALUE);
    d->lat[L_ENV].v = F32(v, V_ENV);
}
static inline __attribute__((always_inline)) float value(const struct gr_pad *d, unsigned k)
{
    const struct pf_par *o = &d->par[k];
    float x = o->e[0].src ? ((const struct pf_src *)o->e[0].src)->v : 0.0f;
    if (!(d->mods >> k & 1u))
        return x;
#pragma GCC unroll 3
    for (unsigned s = 1; s < 4u; s++)
        if (o->e[s].src)
            x += o->e[s].amt * ((const struct pf_src *)o->e[s].src)->v;
    return x < 0.0f ? 0.0f : x > o->hi ? o->hi : x;
}
/* the knobs' curves, stock's (FUN_080596b0, FUN_08059158) */
static int32_t size_of(float x)
{
    const int32_t s = (int32_t)(1200.0f + x * 47744.0f);
    return s < 840 ? 840 : s - s % 840;
}
static void density_of(float x, int32_t *gap, int32_t *count)
{
    if (x < 0.5f) {
        const float y = (0.5f - x) + (0.5f - x);
        *gap = (int32_t)(256.0f + y * y * y * 9.0f * 48000.0f) / 3;
        *count = 3;
    } else {
        *gap = 0;
        *count = (int32_t)(((x - 0.5f) + (x - 0.5f)) * 5.0f + 3.0f);
    }
}
static int32_t window_of(float x)
{
    return (int32_t)(256.0f + x * x * x * 38.0f * 48000.0f) - 256;
}
static inline uint32_t draw_bits(struct gr *r)
{
    r->rng = r->rng * 1664525u + 1013904223u;
    return r->rng;
}
static inline float draw_unit(struct gr *r) { return (float)(draw_bits(r) >> 8) * (1.0f / 16777216.0f); }      /* 0 .. 1 */

/* ---- audio: Pitch Rnd ---- */
/* the semitones of a set, up and down, bit 0 the note itself; Shimmer: up only */
static const uint16_t sets[GR_MODES] = {0, 0xfff, 0x001, 0x081, 0xab5, 0x5ad, 0x4a9, 0x001};
static const float semis[13] = {1.0f, 1.0594631f, 1.1224620f, 1.1892071f, 1.2599211f, 1.3348399f, 1.4142136f, 1.4983071f, 1.5874011f,
                                1.6817928f, 1.7817974f, 1.8877486f, 2.0f};
static float exp2_near(float x)            /* -1 .. 1: under 0.4 cents off */
{
    return 1.0f + x * (0.69314718f + x * (0.24022651f + x * (0.05550411f + x * (0.00961813f + x * 0.00133336f))));
}
/* a random detune within x octaves, to the set's nearest */
static float detune(struct gr *r, float x, unsigned mode)
{
    float y = x * (2.0f * draw_unit(r) - 1.0f);
    if (mode - 1u >= GR_MODES - 1u)
        return exp2_near(y);
    if (mode == 7u)
        y = y < 0.0f ? -y : y;
    const int s = (int)(y * 12.0f + (y < 0.0f ? -0.5f : 0.5f));
    const unsigned set = sets[mode];
    int best = 0;
    for (int e = 0; e <= 12; e++) {        /* the nearest of the set, the lower first */
        const int lo = s - e, hi = s + e;
        if (lo >= -12 && (set >> ((lo + 12) % 12) & 1u)) {
            best = lo;
            break;
        }
        if (hi <= 12 && (set >> ((hi + 12) % 12) & 1u)) {
            best = hi;
            break;
        }
    }
    return best >= 0 ? semis[best] : 0.5f * semis[best + 12];
}

/* ---- audio: a grain is born ---- */
/* the streamer has the 8,192 frames `at` is in (its own look-up: FUN_08074a00) */
__attribute__((noinline)) int gr_loaded(uint32_t src, int32_t at)
{
    const uint32_t st = U32(src, 0x20u), file = U32(src, 0x24u), blk = (uint32_t)at >> 13;
    if (!st || file >= 0x240u || at < 0)
        return 1;
    const unsigned h = *(const volatile uint16_t *)(uintptr_t)(st + 0x434cu + 2u * file);
    if (h == 0xffffu || blk >= 0x5dcu || at >= fw_frames(src))
        return 1;
    const unsigned c = *(const volatile uint16_t *)(uintptr_t)(U32(st, (h + 0x219cu) * 4u) + 2u * blk);
    return c != 0xffffu && U32(st, c * 0x1cu + 0x18u) == file && U32(st, c * 0x1cu + 0xcu) == blk;
}
static int32_t wrapped(int32_t c, int32_t from, int32_t len, float by)
{
    int32_t x = (c - from + (int32_t)((float)len * by)) % len;
    return from + (x < 0 ? x + len : x);
}

/* where, how fast, how loud: at the grain's first frame (`start`: from the block's; before 0 it is late, and enters its window
   that much later, as stock's do at a note's start). Stock's arithmetic and its random draws in their order (FUN_08057ab0); the
   settings that have a source are read here, for this grain */
static __attribute__((noinline)) void born(struct gr *r, const uint8_t *A, struct gr_pad *d, struct gr_voice *y, const int32_t *now, uint8_t *v,
                                           grain *g, int32_t start)
{
    const int32_t size = (int32_t)(g->wlen & LENGTH), half = size >> 1, t = start + half;
    const unsigned mods = d->mods, fwd = v[V_FWD];
    const uint32_t src = U32(v, V_SRC);
    const float speed = fw_sum(v + V_SPEED);
    /* stock works a grain's place out when the one before it in its place ends, up to 3 s ahead, as if the playhead went on at Speed
       alone (a note above or below the root moves it faster or slower): the same here while nothing of ours moves it */
    const uint32_t since = (uint32_t)(*now - g->when);
    const int as_stock = y->scan == 0.0f && F32(v, V_SPEED_HI) == SPEED_TOP && since <= (uint32_t)(y->cyc + 40000);
    const int32_t move = (int32_t)((double)(t + (as_stock ? (int32_t)since : 0)) * (double)speed + 0.5);
    int32_t c = as_stock ? g->from : I32(v, V_POS);
    if (d->note)
        lat(d, v);
    if (A[A_FIXED])
        c = I32(A, A_FIXED_AT) * fw_frames(src) / 1000;
    c = fwd ? c + move : c - move;
    const int32_t win = mods >> GR_WIN & 1u ? window_of(value(d, GR_WIN)) : I32(A, A_WIN);
    int32_t spread = 0;
    if (win > 0) {
        const int32_t a = fw_rand(), b = fw_rand();
        spread = a * b % win - (win >> 1);
    }
    if (y->scan != 0.0f || y->good != 0.0f || (mods >> GR_WIN & 1u)) {
        /* a place the card may not have given yet: until it has, from where the last grain's was */
        const int32_t len = I32(A, A_LENGTH), from = I32(A, A_START);
        if (len > 0) {
            const int32_t to = y->scan != 0.0f ? wrapped(c + spread, from, len, y->scan) : c + spread, at = to - (int32_t)((double)speed * (double)half + 0.5);
            const int32_t first = at < 0 ? 0 : at, all = (int32_t)((float)size * F32(v, V_RATE)), reach = all < 8192 ? all : 8192;
            if (gr_loaded(src, first) && gr_loaded(src, first + reach)) {
                y->good = y->scan;
                c = to;
            } else {
                fw_hint(src, first);
                c = y->good != 0.0f ? wrapped(c, from, len, y->good) : c;
            }
        }
    } else
        c += spread;
    if (I32(A, A_ROOT)) {
        const int32_t per = (int32_t)(48000.0f / fw_note_hz2(fw_note_hz1(A + A_ROOT)));
        if (per) {
            const int32_t a = c - I32(v, V_FROM), b = t + *now - I32(v, V_WHEN);
            int32_t e = (a % per - b % per + per) % per;
            if (e > per / 2)
                e -= per;
            c -= e;
        }
    }
    const float rnd = mods >> GR_PAN & 1u ? value(d, GR_PAN) : F32(A, A_PAN);
    float pan = 0.0f;
    if (rnd != 0.0f)
        pan = ((float)(fw_rand() & 0xff) - 128.0f) * rnd * 0.0078125f;
    float rate = F32(v, V_RATE), level = 1.0f;
    const float dp = value(d, GR_PITCH), dl = value(d, GR_LEVEL);
    if (dp > 0.0f) {
        rate *= detune(r, dp, (unsigned)(int)(value(d, GR_MODE) + 0.5f));
        rate = rate > 7.9f ? 7.9f : rate;
    }
    if (dl > 0.0f)
        level = 1.0f - dl * draw_unit(r);
    int32_t late = start < 0 ? -start : 0;
    late = late < size ? late : size - 1;
    c -= (int32_t)((double)speed * (double)half + 0.5);
    c = fwd ? c + late : c - late;
    g->pos = c < 0 ? 0 : c;
    g->gl = fw_pan_l(pan) * level;
    g->gr = fw_pan_r(pan) * level;
    g->phase = 0.0f;
    g->rate = rate;
    g->delay = start < 0 ? 0 : -start;
    g->left = size - late;
    g->wpos = late;
    g->wlen = (uint32_t)size | OURS;
    g->next = 0;
    g->on = 1;
}
#define UNBORN 0x10000000u                 /* in a length too: it waits, and is read when it starts */

/* the clock says `start`: a grain that is free by then, the one stock would take first */
static int give(grain *G, unsigned first, int32_t start, int32_t size, int32_t total, grain **out)
{
    unsigned k = first;
    int32_t soon = 0x7fffffff;
    *out = 0;
    for (unsigned i = 0; i < 8u; i++, k = i <= first ? i - 1u : i) {
        grain *g = &G[k];
        if (!g->on || g->left <= 0 || (g->wlen & MARK)) {
            g->on = 1;
            g->next = 0;
            g->delay = -start;
            g->left = size;
            g->wpos = 0;
            g->wlen = (uint32_t)size | OURS | UNBORN;
            *out = start < total ? g : 0;
            return start;
        }
        const int32_t end = g->left - g->delay;
        if (!g->next && end <= start) {
            g->next = 1;
            g->wait = start - end;
            g->size = size;
            return start;
        }
        if (!g->next && end < soon)
            soon = end;
    }
    return soon;                           /* none: the first that ends (its number is found again) */
}

static __attribute__((noinline)) void note_starts(struct gr *r, const uint8_t *A, struct gr_pad *d, struct gr_voice *y, const int32_t *now, uint8_t *v,
                                                  grain *G, int32_t sc)
{
    for (unsigned k = 0; k < 8u; k++) {
        grain *g = &G[k];
        g->on = 0;
        g->next = 0;
        g->left = 0;
        g->from = I32(v, V_POS);
        g->when = *now;
        if (k >= y->count)
            continue;
        g->wlen = (uint32_t)y->size | OURS;
        const int32_t start = (int32_t)k * y->cyc / y->count + (k && y->gap ? sc : 0) - (y->size >> 1);
        if (start < 128)
            born(r, A, d, y, now, v, g, start);
        else {
            g->on = 1;
            g->delay = -start;
            g->left = y->size;
            g->wpos = 0;
            g->wlen |= UNBORN;
        }
    }
    y->b = y->t = y->cyc - (y->size >> 1);
    y->n = 0;
}

/* grains stock started, still sounding or waiting, as the pad comes into use: they go on as they are, the clock after them */
static __attribute__((noinline)) void adopt(struct gr_voice *y, const int32_t *now, const uint8_t *v, grain *G, int32_t sc)
{
    const int32_t s0 = -G[0].delay - G[0].wpos;
    unsigned n = 1;
    for (unsigned k = 0; k < 8u; k++) {
        grain *g = &G[k];
        if (!g->on || !(g->wlen & UNBORN)) {
            g->from = I32(v, V_POS);
            g->when = *now;
        }
        if (!g->on)
            continue;
        if (k && k < y->count && -g->delay - g->wpos - (y->gap ? sc : 0) >= s0)
            n++;
        g->gl = fw_pan_l(g->pan);
        g->gr = fw_pan_r(g->pan);
        g->next = 0;
        g->wlen = (g->wlen & (LENGTH | UNBORN)) | OURS;      /* (one of stock's that waits has its place already) */
    }
    y->b = n < y->count ? s0 : s0 + y->cyc;
    y->n = (uint8_t)(n < y->count ? n : 0);
    y->t = y->b + (int32_t)y->n * y->cyc / y->count;
}

/* grains stock started in our places as Density was turned, not asked for: they rest on */
static __attribute__((noinline)) void stray(grain *G)
{
    for (unsigned k = 1; k < 8u; k++)
        if (G[k].on && (G[k].wlen < OURS || (G[k].wlen & MARK))) {
            G[k].on = 0;
            G[k].left = 0;
            G[k].wlen = OURS;
        }
}

/* once a block for each of our voices: its first grain's turn */
static __attribute__((noinline)) void voice(struct gr *r, uint8_t *A, struct gr_pad *d, struct gr_voice *y, const int32_t *now, uint8_t *v, int32_t total)
{
    grain *G = (grain *)(uintptr_t)U32(v, V_GRAINS);
    const unsigned mods = d->mods;
    int32_t gap, count;
    if (d->turned || I32(A, A_GAP) != PARKED)
        stray(G);
    if (d->note)
        lat(d, v);
    int32_t size = mods >> GR_SIZE & 1u ? size_of(value(d, GR_SIZE)) : (int32_t)(U32(A, A_SIZE) & LENGTH);
    if (mods >> GR_DENS & 1u) {
        const float x = value(d, GR_DENS);
        gap = y->gap;
        count = y->count;
        if (x != y->dens || y->num != U32(v, V_NUM)) {
            y->dens = x;
            density_of(x, &gap, &count);
        }
    } else if (I32(A, A_GAP) == PARKED) {
        gap = d->gap;
        count = d->count;
    } else {
        gap = I32(A, A_GAP);
        count = I32(A, A_GRAINS);
    }
    if (!(mods >> GR_DENS & 1u))
        y->dens = -1.0f;                   /* (a slot that comes back is worked out again) */
    /* (stock's are 3 .. 8 grains of 840 frames and up; divided by below, and a division by 0 stops the unit) */
    size = size < 840 ? 840 : size;
    count = count - 1u < 8u ? count : 1;
    /* Freeze: the voice's Speed at that much less, by its top */
    const float ice = value(d, GR_FREEZE);
    F32(v, V_SPEED_HI) = SPEED_TOP;
    if (ice > 0.0f)
        F32(v, V_SPEED_HI) = fw_sum(v + V_SPEED) * (1.0f - ice);
    const float to = value(d, GR_SCAN), glide = value(d, GR_GLIDE);
    const int32_t sc = mods >> GR_SCAT & 1u ? SCATTER[(int)(value(d, GR_SCAT) * 1000.0f + 0.5f) * 96 / 1000] : I32(A, A_SCAT);
    const unsigned fresh = G[0].wlen & MARK;          /* (stock started the first by itself: a note, or a pad set up again under one) */
    if (fresh || y->num != U32(v, V_NUM)) {
        y->num = U32(v, V_NUM);
        y->size = size;
        y->gap = gap;
        y->count = (uint8_t)count;
        y->cyc = gap * count + size;
        y->scan = y->good = to;
        if (fresh)
            note_starts(r, A, d, y, now, v, G, sc);
        else {
            y->good = 0.0f;                /* (stock's grains: no Scan yet) */
            adopt(y, now, v, G, sc);
        }
    } else {
        if (glide > 0.0f)
            y->scan += (to - y->scan) * (128.0f / (128.0f + 48000.0f * glide * glide));
        else
            y->scan = to;
        y->t -= total;
        y->b -= total;
        if (size != y->size || gap != y->gap || count != y->count) {
            const int32_t cyc = gap * count + size;
            if (y->t > 0)
                y->t = (int32_t)((float)y->t * ((float)cyc * (float)y->count) / ((float)y->cyc * (float)count));
            y->b = y->t;
            y->n = 0;
            y->size = size;
            y->gap = gap;
            y->count = (uint8_t)count;
            y->cyc = cyc;
        }
    }
    while (y->t < total) {
        const int32_t by = y->n && gap ? sc : 0;
        int32_t start = y->t + by;
        const float wide = value(d, GR_SPACE);
        if (wide > 0.0f)
            start += (int32_t)(wide * draw_unit(r) * (float)y->cyc / (float)y->count);
        start = start < 0 ? 0 : start;
        grain *g;
        const int32_t got = give(G, y->n, start, size, total, &g);
        if (got != start) {                /* all eight sound: when the first of them ends */
            const int32_t to = got < total ? got - by : total;
            y->b += to - y->t;
            y->t = to;
            continue;
        }
        if (g)
            born(r, A, d, y, now, v, g, start);
        if (++y->n >= y->count) {
            y->n = 0;
            y->b += y->cyc;
        }
        y->t = y->b + (int32_t)y->n * y->cyc / y->count;
    }
}

static int length(const void *buf)
{
    const int32_t *n = (const int32_t *)buf;
    return n[1] ? n[1] : n[0];
}

/* n frames of a grain, from `off` in the block on: gran_b2.c's fast path (what we start is always in its range), its gains worked
   out at its birth */
static void sound(const uint8_t *v, grain *g, void *tmp, void *rs, void *out, int total, int off)
{
    int n = total - off;
    const uint32_t src = U32(v, V_SRC);
    const int room = length(tmp), plain = g->rate == 1.0f;
    int need = plain ? total : (int)      /* (stock's: at 1.0 a block whatever its delay) */
                             ((uint32_t)(int)((float)n * g->rate) + 8u);
    need = need < room ? need : room;
    float *in[2] = {0, 0}, *to[2] = {0, 0};
    fw_channels(tmp, &in[0], &in[1]);
    fw_reader(src, in[0], in[1], need, (int)g->pos);
    if (plain)
        g->pos += need;
    else {
        fw_channels(rs, &to[0], &to[1]);
        int at = 0;
        rs2(in[0], in[1], to[0], to[1], g->rate, g->phase, need - 4, n, &at, &g->phase);
        g->pos += at;
        in[0] = to[0];
        in[1] = to[1];
        to[0] = to[1] = 0;
    }
    fw_channels(out, &to[0], &to[1]);
    n = n < g->left ? n : g->left;
    const uint32_t w = (uint32_t)g->wpos, len = g->wlen & LENGTH;
    const uint32_t a = w << 13, q = a / len, x = (a - q * len) << 14, h = x / len, l = ((x - h * len) << 14) + len - 1;
    const uint32_t sq = 0x2000u / len, z = (0x2000u - sq * len) << 14, sh = z / len, sl = ((z - sh * len) << 14) + len - 1;
    mix4(in[0], in[1], to[0] + off, to[1] + off, g->gl, g->gr, (h << 18) + ((l / len) << 4), (WINDOW >> 2) + q, (sh << 18) + ((sl / len) << 4),
         sq, n);
    g->wpos = (int32_t)w + n;
    g->left -= n;
}

/* one grain, one block (gran_b2.c gran_grain_b2, a grain with a mark) */
void gr_grain_b2(uint8_t *A, const int32_t *now, uint8_t *v, grain *g, void *tmp, void *rs, void *out)
{
    const int32_t total = length(out);
    struct gr *r = 0;
    struct gr_pad *d = 0;
    struct gr_voice *y = 0;
    const int births = g->idx == 0 || (g->wlen & UNBORN) || g->left <= total;
    if (births) {
        uint8_t *j = j3_block_b2();
        struct pf *f = j ? pf_state(j) : 0;
        const uint32_t id = U32(A, A_ID), at = ((uint32_t)v - U32(A, A_POOL)) / VOICE;
        if (!f || at >= VOICES || (id & ~0x303u)) {
            g->on = 0;
            return;
        }
        r = &f->gr;
        d = &r->p[(id >> 8) * 4u + (id & 3u)];
        y = &r->v[at];
        if (g->idx == 0) {
            voice(r, A, d, y, now, v, total);
            if (g->left <= 0)
                return;                    /* it rests */
        }
    }
    int32_t off = -g->delay;
    if (off >= total) {
        g->delay = total - off;
        return;
    }
    if (g->wlen & UNBORN)
        born(r, A, d, y, now, v, g, off);
    g->delay = 0;
    for (;;) {
        const int32_t last = g->left;
        sound(v, g, tmp, rs, out, total, off);
        if (g->left > 0)
            return;
        g->from = I32(v, V_POS);
        g->when = *now;
        if (!g->next) {                    /* it rests until the clock wants one */
            g->left = 0;
            g->on = g->idx == 0;           /* (the first is asked every block) */
            return;
        }
        off += last + g->wait;
        g->wlen = (uint32_t)g->size | OURS;
        g->next = 0;
        g->left = g->size;
        g->wpos = 0;
        if (off >= total) {
            g->delay = total - off;
            g->wlen |= UNBORN;
            return;
        }
        born(r, A, d, y, now, v, g, off);
        g->delay = 0;
    }
}

/* ---- audio: a block ---- */
static uint8_t *pad0_of(const uint8_t *engine)
{
    uint32_t p = U32(engine, ENG_LAST_SEQ);
    for (unsigned i = 0; i < 2; i++) {
        if ((p & 3u) || p - 0xc0000000u >= 0x4000000u - 0x15000u)
            return 0;
        p = *(const uint32_t *)(p + 0x10);
    }
    return !(p & 3u) && p - 0xc0000000u < 0x4000000u - 0x15000u && *(const uint32_t *)p == PADS_VT ? (uint8_t *)p : 0;
}

static __attribute__((noinline)) void bind(const uint8_t *engine, const uint8_t *j, struct pf *f, uint8_t *B, unsigned p)
{
    struct gr *r = &f->gr;
    struct gr_pad *d = &r->p[p];
    const unsigned nmail = d->nmail > 12u ? 0u : d->nmail, had = r->lfos >> (p * 2u) & 3u;
    unsigned mods = 0, note = 0, lfos = 0;
    uint32_t seqs[2] = {0, 0};
    uint8_t *m = master_block_b2();
    struct lfo_state *ls = m ? (struct lfo_state *)(m + LFO_OFFSET) : 0;
    for (unsigned a = d->mods; a; a &= a - 1u) {
        struct pf_par *o = &d->par[__builtin_ctz(a)];
        o->e[1].src = o->e[2].src = o->e[3].src = 0;
    }
    for (unsigned i = 0; i < nmail; i++)
        if (STEPMOD_IS_SRC(d->mail[i].code)) {
            const unsigned at = d->mail[i].k * 3u + d->mail[i].slot;
            seqs[at >> 5] |= 1u << (at & 31u);
        }
    for (unsigned w = 0; w < 2u; w++) {
        for (uint32_t gone = d->seqs[w] & ~seqs[w]; gone; gone &= gone - 1u) {
            const unsigned at = w * 32u + (unsigned)__builtin_ctz(gone);
            seqsrc_state(p, gr_ids[at / 3u], at % 3u, 0);
        }
        d->seqs[w] = seqs[w];
    }
    for (unsigned i = 0; i < nmail; i++) {
        const struct pf_mail *t = &d->mail[i];
        const unsigned code = t->code;
        const void *src;
        mods |= LR_IS_SRC(code) ? 1u << t->k : 0u;
        if (LR_IS_SRC(code))
            continue;
        if (code == 0x0du || code == 0x0eu || code == 4u || code == 1u) {
            src = &d->lat[code == 0x0du ? L_VEL : code == 0x0eu ? L_KEY : code == 4u ? L_LFO : L_ENV];
            note |= 1u << t->k;
        } else if (code == 5u || code == 6u) {
            src = ls ? &ls->l[p][code - 5u] : 0;
            lfos |= src ? 1u << (code - 5u) : 0u;
        } else if (!(src = pf_global(engine, B, code)))
            src = seqsrc_state(p, gr_ids[t->k], t->slot, code);
        if (!src)
            continue;
        d->par[t->k].e[t->slot + 1u].src = src;
        d->par[t->k].e[t->slot + 1u].amt = (float)t->amt * (t->k == GR_MODE ? 0.001f * (float)(GR_MODES - 1) : 0.001f);
        mods |= 1u << t->k;
    }
    for (unsigned a = d->mods | mods; a; a &= a - 1u) {
        struct pf_par *o = &d->par[__builtin_ctz(a)];
        unsigned n = 0;
        for (unsigned s = 0; s < 4u; s++)
            if (o->e[s].src)
                o->ord[n++] = (uint8_t)s;
        o->n = n;
    }
    d->mods = (uint16_t)mods;
    d->note = (uint16_t)note;
    r->lfos = (r->lfos & ~(3u << (p * 2u))) | lfos << (p * 2u);
    f->lent = f->rv.lfos | r->lfos | f->tx.lfos;
    if ((had & ~lfos) && ls)
        fxs_lfo_gone(j, ls, p, had & ~lfos);
    for (unsigned i = 0; i < nmail; i++) {
        const struct pf_mail *t = &d->mail[i];
        if (!LR_IS_SRC(t->code))
            continue;
        uint8_t *P = B[0x29] ? B : B + CELL_A;
        struct { uint32_t type, z4, id, target, slot; uint16_t code; int16_t amt; } c =
            {0x3a, 0, U32(P, 0x18u), gr_ids[t->k], t->slot, t->code, (int16_t)t->amt};
        lr_setup_pad(P, (uint8_t *)&c, 1);
        lr_setup_end();
    }
}

void gr_lfos(const struct pf *f)
{
    uint8_t *m = f->gr.lfos ? master_block_b2() : 0;
    if (m)
        ((struct lfo_state *)(m + LFO_OFFSET))->active |= f->gr.lfos;
}

/* the pad's grains are ours from here on (THE MARK) */
static inline __attribute__((always_inline)) void marked(struct gr *r, struct gr_pad *d, uint8_t *A)
{
    const uint32_t s = U32(A, A_SIZE);
    if (I32(A, A_GAP) != PARKED) {
        d->gap = I32(A, A_GAP);
        d->count = I32(A, A_GRAINS);
        I32(A, A_GAP) = PARKED;
        I32(A, A_GRAINS) = 1;              /* (a note starts one of stock's, for the mark; ours are started then) */
        d->turned = 1;                     /* (for a note after a turn within one block: gr_find) */
    }
    if (s >> 30)
        return;
    U32(A, A_SIZE) = s | MARK;
    for (unsigned i = 0, n = U32(A, A_COUNT); i < n && i < 16u; i++) {        /* the grains that sound: at their voice's next block */
        const uint8_t *v = (const uint8_t *)U32(A, A_VOICES + 4u * i);
        const uint32_t at = ((uint32_t)v - U32(A, A_POOL)) / VOICE;
        grain *g = at < VOICES && v[0] ? (grain *)(uintptr_t)U32(v, V_GRAINS) : 0;
        if (g && g->on && g->wlen < OURS) {
            r->v[at].num = U32(v, V_NUM) - 1u;
            for (unsigned k = 0; k < 8u; k++)
                if (g[k].wlen < OURS) {
                    g[k].wlen |= OURS;
                    g[k].delay = -g[k].delay;
                }
        }
    }
}

void gr_find(const struct pf *cf, uint32_t id)
{
    struct gr *r = (struct gr *)(uintptr_t)&cf->gr;
    const unsigned p = (id >> 8 & 3u) * 4u + (id & 3u);
    if (r->on >> p & 1u && U32(r->A[p], A_ID) == id)
        marked(r, &r->p[p], r->A[p]);
}

void gr_block(const uint8_t *engine, struct pf *f)
{
    struct gr *r = &f->gr;
    uint8_t *P0 = pad0_of(engine);
    const uint8_t *j = j3_block_b2();
    if (!P0 || !j)
        return;
    const unsigned req = __atomic_load_n(&r->req, __ATOMIC_ACQUIRE), used = r->used;
    for (unsigned go = r->on | used | req; go; go &= go - 1u) {
        const unsigned p = (unsigned)__builtin_ctz(go), bit = 1u << p;
        uint8_t *B = P0 + ((p & 3u) * 4u + (p >> 2)) * PAD_STEP, *A = B + CELL_A;
        struct gr_pad *d = &r->p[p];
        if (req & bit) {
            bind(engine, j, f, B, p);
            __atomic_fetch_and(&r->req, (uint16_t)~bit, __ATOMIC_SEQ_CST);
        }
        if ((used & bit) && A[A_GRAN]) {
            r->A[p] = A;
            r->on |= (uint16_t)bit;
            d->turned = 0;
            marked(r, d, A);
        } else if (r->on & bit) {          /* its notes go on as ours, by its knobs; the next are stock's */
            r->on &= (uint16_t)~bit;
            U32(A, A_SIZE) &= LENGTH;
            if (I32(A, A_GAP) == PARKED) {
                I32(A, A_GRAINS) = d->count;
                I32(A, A_GAP) = d->gap;
            }
        }
    }
}

/* GUI (padfx.c pdfx_heard): VEL, KEY, LFO 1, ENV as the last grain that asked had them */
int gr_heard(const struct pf *f, unsigned p, unsigned k, int *out)
{
    const struct gr_pad *d = &f->gr.p[p];
    if (!(*(const volatile uint16_t *)&d->mods >> k & 1u))
        return 0;
    const float x = value(d, k);
    *out = (int)(k == GR_MODE ? x + 0.5f : x * 1000.0f + 0.5f);
    return 1;
}
