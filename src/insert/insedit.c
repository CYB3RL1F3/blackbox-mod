/*
 * A pad's insert, Transient, Input, LFO 2 / LFO 3 and Stretch edits reach the engine's copy at once (2.6). Bank 2.
 * Original 1010music Blackbox, firmware 3.1.9.
 *
 * The engine never gets these settings as messages: insert_tick, lfo_tick and stretch_tick (bank 1, from duck_block)
 * read the app's stores themselves, one pad per audio block, so an edit was heard up to 16 blocks later (42.7 ms, a
 * continuous turn stepping at 23 Hz). Stock's own settings reach the engine with the app's set: FUN_0809fa50 stores
 * the value, then posts it (bl FUN_0804c59c @0x0809fbe2, the post every layer and the global cell share). That post
 * comes here (insert_thunk.S ins_post, rn_hook with bank 2 live; without it stock's post alone, as before): stock's
 * post first, unchanged, then, for a pad cell (layer 0, rows 0..3) and one of these ids, the edited pad's entry is
 * worked out from its store at once, the way the tick works it out (the same code, so the same values: the tick's
 * next pass over the pad writes them again unchanged). Nothing is done for any other post, so with no edit there is
 * no added work anywhere and the sound is the same to the bit.
 * The app's task writes; the audio task (priority 3) reads, and may run between any two instructions here. So the
 * values are worked out first, in a copy, and written in an order where every in-between state is harmless: the
 * marks for insert_dsp.c / transient.c first, then the knobs, then the word holding type and model in one store, so
 * the audio never sees a type with the last type's model; a block that falls between the marks and that word sees
 * the old effect with its knobs, or a switch without its fade (2.5's clean start). The audio's own tick writes these
 * entries from the same store, so the two only ever agree. (No interrupt masking: nothing needs it.)
 * A pad's MUTE (the Input row is silenced on a muted pad, insert.c) arrives by the app's own message 0x44 (the Pads
 * screen's MUTE, the Mixer's Mute view, a Solo: solo.c), whose handler posts the engine's mute (param 100) through the
 * same function, bl FUN_0804c59c @0x080a1d5e (patches/master.py sends that call to ins_post too). Its value is "muted"
 * (the message's "unmuted" word == 0), and stock stores that very value in the pad's record (APP_MUTED, strb
 * @0x080a1d86) right after the post returns, from the same message's pad. Only that call site (its return address)
 * and that id do this: the record byte is stored here first (the same byte stock stores next, so a block in between
 * reads the new state), then the pad's input byte is worked out the way the tick works it out, so the line follows the
 * mute in the next block, with the voices (stock's post), instead of up to 16 blocks later.
 */
#include <stdint.h>
#include "insert/insert.h"
#include "padfx/padfx_dsp.h"
#include "modulation/lfo.h"
#include "stretch/stretch.h"
#include "midi/pgm.h"

#define FN(addr) ((addr) | 1u)
typedef int (*post_fn)(void *bus, uint32_t cell, uint32_t id, int32_t value, int32_t a, int32_t b);
typedef int (*setting_fn)(const void *store, unsigned param);
#define fw_post    ((post_fn)FN(0x0804c59c))
#define fw_setting ((setting_fn)FN(0x08093e9c))

uint8_t *master_block_b2(void);                              /* padshape.c: master.c's block, or 0 */
void rv_row(uint32_t cell, int32_t value);                   /* revmod.c */
int rv_post(void *bus, uint32_t cell, uint32_t id, int32_t value, int32_t a, int32_t b);     /* revmod.c */
#define INS_OFFSET  (0x56800u + 0xb000u)                     /* insert.c's bank */
#define APP_PADS    (0x24020088u + 0x1840u)                  /* app pad stores: + row * 0xf0 + col * 0x30 */
#define APP_MUTED(q) (*(const volatile uint8_t *)(0x24020088u + 0x8a88u + ((q) >> 2) * 0x78u + ((q) & 3u) * 0x18u + 0xdu))

/* insert.c's ids */
#define P_INS        0x1b6
#define P_INS_PH     0x1b7
#define P_INS_FL     0x1b8
#define P_INS_RATE   0x1b9
#define P_INS_MIX    0x1be
#define P_INS_GATE   0x1c2
#define P_INS_IN     0x1c7
#define P_INS_TR     0x170
/* lfo.c's, stretch.c's */
#define P_LFO        0x1a9
#define P_STRETCH    0x14c
#define LFO_WAVES    12
#define LFO_RATES    15
#define STR_BYTES    0x58000u                                /* stretch.c's area */
#define P_REVERSE    0x6c                                    /* POS' Reverse: revmod.c */
#define P_CREV       0x186                                   /* ... a Clip's */
#define P_MUTE       0x64                                   /* the engine's mute (app message 0x44's post) */
#define MUTE_RET     0x080a1d62u                            /* the return address of that post (bl @0x080a1d5e) */

typedef uint32_t __attribute__((may_alias)) word_t;

static float knob(const void *store, unsigned param)      /* insert.c's knob() */
{
    int v = fw_setting(store, param);
    return (float)(v < 0 ? 0 : v > 1000 ? 1000 : v) * 0.001f;
}

struct ins_bank {                                            /* insert.c's, as laid out there */
    uint32_t magic, scan;
    struct ins_set set[16];
    struct ins_state st[16];
    uint8_t in_from[16];                                     /* 2.12: the source the last switch left (sw_at) */
    uint32_t in_on[16];                                      /* 2.6: an edit switched the input (IN_ON_KEY + the source it
                                                                left << 16 | block) */
    uint32_t in_at[16];                                      /* 2.6: ins_input's (the whole count: no wrap to alias) */
    uint32_t sw_at[16];                                      /* 2.12: the block an edit's switch was played in */
    uint32_t two_at[16], two_end[16];                        /* In 1+2 (in_two): the last block it gave the pad's mix two channels
                                                                in; once it is off, the block that is the first to have one again */
    uint8_t two[16];                                         /* and what that block was: TWO_ */
    uint32_t clip_at[16];                                    /* the last block a Clip / Slicer pad's own part had the line in */
};
#define IN_ON_KEY    0x494e0000u                             /* the mark's high half: SDRAM as it powers up is not one */
#define IN_ON_BLOCKS 16u                                     /* a mark older than this is stale: not faded */
#define IN_LOOK      0x20000000u                             /* in_at, that far off: no block ago, for a pad of padfx_dsp.c's too */

/* the source a mark says the line was taken from (0: it was off), or -1: no mark */
static inline int from_of(uint32_t mark, uint32_t now)
{
    const uint32_t f = (mark - IN_ON_KEY) >> 16;
    return f <= IN_STEREO && (uint16_t)((uint16_t)now - (uint16_t)mark) <= IN_ON_BLOCKS ? (int)f : -1;
}

/* an edit (ins_refresh, mute) takes pad q's input from `was` (0: off) to another source: the next block fades from one
   to the other (ins_input). Stored before the input byte, so the audio never sees the new one without its mark; and in_at
   is put off, so that block looks for it. A switch no block has played yet: what sounds is still what that one left */
static void in_on(struct ins_bank *b, unsigned q, unsigned was)
{
    uint32_t old = __atomic_load_n(&b->in_on[q], __ATOMIC_RELAXED), now;
    int f;
    do {
        now = INS_AUDIO_BLOCKS;
        f = from_of(old, now);
    } while (!__atomic_compare_exchange_n(&b->in_on[q], &old, IN_ON_KEY + ((f < 0 ? was : (unsigned)f) << 16) + (uint16_t)now, 0,
                                          __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST));
    if (was)
        ((volatile uint32_t *)b->in_at)[q] = now + IN_LOOK;
}
_Static_assert(__builtin_offsetof(struct ins_bank, set[1].fx34) == INS_FX34_AT(1), "insert.c's bank");
_Static_assert(sizeof(struct ins_bank) <= 0x21800, "insert.c: repeat.c has what follows");

/* insert.c insert_tick's work for pad q, into a copy of its entry, then the copy written whole. And when the edit
   switches the effect (type, model, the Transient's Model) or takes the Transient's Attack / Sustain off 0 / 0, the
   pad's state is told when (insert_dsp.c fades the switch, transient.c primes the followers, if the pad is rendered
   within INS_LIVE_BLOCKS of now: it was sounding). */
static void ins_refresh(uint8_t *m, unsigned q, const void *store)
{
    struct ins_bank *b = (struct ins_bank *)(m + INS_OFFSET);
    if (b->magic != INS_MAGIC)
        return;                                              /* insert.c sets the bank up on the audio's next block */
    struct ins_set *p = &b->set[q], v;
    const volatile word_t *from = (const volatile word_t *)p;
    word_t *to = (word_t *)&v;
    for (unsigned i = 0; i < sizeof v / 4; i++)
        to[i] = from[i];
    const unsigned was = v.type, was_model = v.model, was_ts = v.ts.model;
    const int was_still = v.ts.attack == 0.0f && v.ts.sustain == 0.0f;
    unsigned type = (unsigned)fw_setting(store, P_INS);
    if (type >= INS_TYPES)
        type = INS_OFF;
    unsigned in = (unsigned)fw_setting(store, P_INS_IN);
    if (in >= IN_SOURCES || APP_MUTED(q))
        in = IN_OFF;
    /* 2.6: Input switched off while on: the mark (insert.h IN_FADING) fades the line out over the pad's next block;
       switched on while off: in_on's mark fades it in; 2.12: to another source: from one to the other */
    if (in && in != (v.input & 3u))
        in_on(b, q, v.input & 3u);
    if (in || (v.input != PFX_LIVE && v.input != IN_HELD))   /* (padfx_dsp.c's ring-out mark stays while no source is on) */
        v.input = (uint8_t)(in || !(v.input & 3u) ? in : IN_FADING | (v.input & 3u));
    if (type == INS_OFF) {
        v.type = INS_OFF;
        if (was != INS_OFF)
            v.model = 0x80 | (b->st[q].fade & PFX_FADE ? PFX_MODEL : 0);   /* the fade-out mark (insert.c insert_on: own buffer) */
    } else {
        unsigned model = 0, models = 1;
        if (type == INS_PHASER) {
            model = (unsigned)fw_setting(store, P_INS_PH);
            models = PH_MODELS;
        } else if (type == INS_FLANGER) {
            model = (unsigned)fw_setting(store, P_INS_FL);
            models = FL_MODELS;
        }
        v.model = (uint8_t)(model < models ? model : 0);
        if (type == INS_TRANS) {
            int mo = fw_setting(store, P_INS_TR);
            v.ts.model = (uint32_t)(mo >= 0 && mo < TS_MODELS ? mo : TS_DIFFER);
            int a = fw_setting(store, P_INS_TR + 1), su = fw_setting(store, P_INS_TR + 2);
            v.ts.attack = (float)(a < -1000 ? -1000 : a > 1000 ? 1000 : a) * 0.001f;
            v.ts.sustain = (float)(su < -1000 ? -1000 : su > 1000 ? 1000 : su) * 0.001f;
            v.ts.speed = knob(store, P_INS_TR + 3);
            v.ts.length = knob(store, P_INS_TR + 4);
            int o = fw_setting(store, P_INS_TR + 5);
            o = o < -12000 ? -12000 : o > 12000 ? 12000 : o;
            v.ts.output = 0.5f + (float)o * (1.0f / 24082.4f);
            v.ts.mix = knob(store, P_INS_TR + 6);
        } else {
            v.mix = knob(store, P_INS_MIX);
            if (type == INS_GATE) {
                v.mix = 1.0f;
                v.thresh = knob(store, P_INS_GATE);
                v.attack = knob(store, P_INS_GATE + 1);
                v.hold = knob(store, P_INS_GATE + 2);
                v.release = knob(store, P_INS_GATE + 3);
                v.floor = knob(store, P_INS_GATE + 4);
            } else {
                v.rate = knob(store, P_INS_RATE);
                v.depth = knob(store, P_INS_RATE + 1);
                v.manual = knob(store, P_INS_RATE + 2);
                v.fb = knob(store, P_INS_RATE + 3);
                v.spread = knob(store, P_INS_RATE + 4);
            }
        }
        v.type = (uint8_t)type;
    }
    const int sw = v.type != was || (v.type != INS_OFF && v.model != was_model) ||
                   (v.type == INS_TRANS && v.ts.model != was_ts);   /* (an Off edit's mark: sw holds) */
    const int resume = !sw && v.type == INS_TRANS && was_still && (v.ts.attack != 0.0f || v.ts.sustain != 0.0f);
    const uint16_t now = (uint16_t)INS_AUDIO_BLOCKS;
    volatile struct ins_state *st = &b->st[q];
    volatile word_t *w = (volatile word_t *)p;
    if (resume && st->ts.magic == TS_MAGIC)
        st->ts.magic = TS_RESUME | now;                      /* before Attack / Sustain: a block between stays frozen */
    if (sw) {
        st->edit_at = now;
        __atomic_fetch_or(&st->fade, 1, __ATOMIC_RELAXED);   /* (the audio task keeps padfx_dsp.c's mark in the same byte) */
    }
    for (unsigned i = 1; i < sizeof v / 4; i++)             /* the knobs */
        w[i] = to[i];
    v.fx34 = p->fx34;                                        /* fx34.c's byte (this task too): kept as it is */
    w[0] = to[0];                                            /* type, model, input, fx34: one store, last */
    pfx_look(m, q);
}

/* lfo.c lfo_tick's settings for pad q (both LFOs) */
static void lfo_refresh(uint8_t *m, unsigned q, const void *store)
{
    struct lfo_state *s = (struct lfo_state *)(m + LFO_OFFSET);
    if (s->magic != LFO_MAGIC)
        return;
    uint32_t v[2][4];
    for (int k = 0; k < 2; k++)
        for (int j = 0; j < 4; j++)
            v[k][j] = (uint32_t)fw_setting(store, P_LFO + 4 * k + j);
    for (int k = 0; k < 2; k++) {
        volatile struct lfo *l = &s->l[q][k];
        l->wave = (uint8_t)(v[k][0] < LFO_WAVES ? v[k][0] : 4);    /* lfo.c: W_SINE */
        l->rate = (uint8_t)(v[k][1] < LFO_RATES ? v[k][1] : 5);
        l->trig = (uint8_t)(v[k][2] < 3 ? v[k][2] : 0);            /* T_FREE */
        l->offset = (v[k][3] > 1000 ? 1000u : v[k][3]) * 4294967u;
    }
}

/* stretch.c stretch_tick's setting for pad q */
static void str_refresh(uint8_t *m, unsigned q, const void *store)
{
    uint32_t a = *(volatile uint32_t *)(m + STR_PTR_OFFSET);
    if (a < 0xc0000000u || a > 0xc4000000u - STR_BYTES || ((struct str_bank *)a)->magic != STR_BANK_MAGIC)
        return;
    int v = fw_setting(store, P_STRETCH);
    ((volatile struct str_bank *)a)->model[q] = (uint8_t)(v > 0 && v < STR_MODELS ? v : STR_STOCK);
}

/* the edited pad's entries, after stock's post (apart: ins_post_b2 stays a small frame on the app's stack while
   stock's post runs) */
/* master.c's block for a pad's cell (layer 0, row and column 0..3); 0 for any other cell, or no block yet */
static uint8_t *pad_block(uint32_t cell)
{
    return cell & ~0x303u ? 0 : master_block_b2();
}

static __attribute__((noinline)) void refresh(uint32_t cell, uint32_t id)
{
    int ins = (id >= P_INS && id <= P_INS_MIX) || (id >= P_INS_GATE && id <= P_INS_IN) || (id >= P_INS_TR && id <= P_INS_TR + 6);
    int lfo = id >= P_LFO && id < P_LFO + 8, str = id == P_STRETCH;
    uint8_t *m = pad_block(cell);
    if (!(ins || lfo || str) || !m)
        return;                                              /* not ours, or not a pad's */
    unsigned q = ((cell >> 8) & 3u) * 4u + (cell & 3u);
    const void *store = (const void *)(APP_PADS + (q >> 2) * 0xf0u + (q & 3u) * 0x30u);
    if (ins)
        ins_refresh(m, q, store);
    else if (lfo)
        lfo_refresh(m, q, store);
    else
        str_refresh(m, q, store);
}

/* app message 0x44's post: pad `cell` muted (1) or not (0). The record byte first, as stock's strb @0x080a1d86 will
   store it, then the input byte as insert_tick works it out from that record (one byte store: the rest of the entry
   is the tick's, as before) */
static __attribute__((noinline)) void mute(uint32_t cell, int32_t muted)
{
    uint8_t *m = pad_block(cell);
    if (!m)
        return;
    struct ins_bank *b = (struct ins_bank *)(m + INS_OFFSET);
    if (b->magic != INS_MAGIC)
        return;                                              /* (insert.c sets the bank up on the audio's next block) */
    unsigned q = ((cell >> 8) & 3u) * 4u + (cell & 3u);
    *(volatile uint8_t *)&APP_MUTED(q) = (uint8_t)muted;
    unsigned in = (unsigned)fw_setting((const void *)(APP_PADS + (q >> 2) * 0xf0u + (q & 3u) * 0x30u), P_INS_IN);
    if (in >= IN_SOURCES || APP_MUTED(q))
        in = IN_OFF;
    volatile struct ins_set *p = &b->set[q];
    if (in && !(p->input & 3u))
        in_on(b, q, IN_OFF);                                 /* unmuted: the line fades in (ins_input) */
    else if (!in && p->input - 1u < 3u && b->clip_at[q] && INS_AUDIO_BLOCKS - b->clip_at[q] < 2u)
        in = p->input | IN_FADING;                           /* muted while a Clip / Slicer pad's clip sounds: it fades out, as an
                                                                Off edit does (any other pad: cut, 2.6's) */
    if (in || p->input != PFX_LIVE)
        p->input = (uint8_t)in;
}

/* insert.c process, with bank 2 live, before its add_input: a pad's live input, but where it goes in as it did on the
   block before and has one source. 1 = this block is done here; 0 = add_input adds it, as before (to the bit, the same
   work).
   THE FADES (2.6; it was a step, a click whenever the input carries signal). The first block the line goes in after an
   edit switched it on (Input switched on, the pad unmuted: in_on's mark) fades it in, 0 -> 1 over the block; switched on
   by the tick (a project load) it goes in whole, as before; after an Off edit (ins_refresh's IN_FADING mark) the next
   block fades out what played on the block before, 1 -> 0, and the mark is taken off (the tick writes Off from then on).
   2.12: an edit that goes from one source to another does both in one block; and both parts of a Clip / Slicer pad fade.
   in_at[q]: the block it last went in (32 bits: 8 aliased after 256 k + 1 blocks off).
   IN 1+2 (2.12) is In 1 on the left and In 2 on the right, always. Stock's mix buffer has one channel until a stereo
   or a panned voice is added (with none, or under a mono WAV, In 1 went to both sides and In 2 nowhere): it gets its
   second one here, a copy of the first, as stock's own FUN_0804d9c0 makes it, and the insert, Saturation, the sends, the
   meter and the bus find two. Nothing jumps: what the insert and Saturation remember of the left side is the right one's
   to start from (in_prime, od_follow), and the insert's right side is let in over the second block (its sweep may be
   anywhere else than the left's: Spread). On the block In 1+2 goes the right side is faded to the left one, and the two
   stay, alike, for TWO_HOLD blocks more: that long Saturation's DC blocker takes to forget what In 2 was.
   A CLIP / SLICER PAD is two parts of the engine, its own and a Sample pad's, and with an input on both render while it sounds,
   its own first. Up to 2.11 the line went in both (6 dB louder while the clip played) and the insert ran twice a block on one
   state (a buzz at the block rate, its sweep at twice its Rate). Now the first part of the block has the line and the insert,
   and the other neither (in_other). So a clip that starts or ends takes them from one part to the other, and nothing jumps:
   Saturation's memory goes with them (od_follow); where the clip has two channels and the pad had one, the insert's right side
   and Saturation's start from the left's, and when it ends they are faded to it and held, as when In 1+2 goes (in_last).
   in_at is that block less the address of the mix buffer, the Sample part's: the clip's part never finds "the block before"
   there, and looks (in_one). */
#define ENGINE_PTR   (*(const volatile uint32_t *)(0x2400a9c0u + 0x9a74u))     /* insert.c's */
#define INPUT_BUS_AT (0x128e0u + 0x1583cu)
#define CLIP_MIX_AT  (0x128e0u + 0x151fcu)                   /* the mix buffer of a pad's Clip / Slicer part (FUN_0805f3a4's 0) */
struct in_buf {                                              /* insert.c struct fw_buf */
    int32_t cap, len;
    float *l, *r;
    uint8_t silent, stereo;
};
_Static_assert(sizeof(struct in_buf) == 20, "FUN_0805f3a4's step: its 1, the Sample part's, comes next");
static inline int in_clip(const struct in_buf *buf)
{
    return (uint32_t)buf == ENGINE_PTR + CLIP_MIX_AT;
}
/* what in_at is less than a block (above) */
static inline uint32_t in_base(const struct in_buf *buf)
{
    return (uint32_t)(buf + in_clip(buf));
}
static int in_samples(const float *p, int n)                 /* insert.c samples_at */
{
    uint32_t a = (uint32_t)p, end = a + 4u * (uint32_t)n;
    return !(a & 3u) && ((a >= 0x20000000u && end <= 0x20020000u) || (a >= 0x24000000u && end <= 0x24080000u)
                         || (a >= 0xc0000000u && end <= 0xc4000000u));
}

/* the input bus's block, with add_input's own checks: the frames to take from it, 0 = none */
static int in_line(const float **il, const float **ir, int n)
{
    uint32_t engine = ENGINE_PTR;
    if ((engine & 3u) || engine < 0x24000000u || engine >= 0x24080000u - INPUT_BUS_AT - sizeof(struct in_buf))
        return 0;
    const volatile struct in_buf *bus = (const volatile struct in_buf *)(engine + INPUT_BUS_AT);
    int bn = bus->len ? bus->len : bus->cap;
    *il = bus->l;
    *ir = bus->stereo ? bus->r : *il;
    if (bus->silent || bn <= 0 || bn > 1024 || !in_samples(*il, bn) || !in_samples(*ir, bn))
        return 0;
    return bn < n ? bn : n;
}

/* source `in` into the mix, faded in, or out, over the block */
static __attribute__((noinline)) void in_fade(unsigned in, int out, float *const *ch, int n)
{
    float *l = ch[0], *r = ch[1];
    const float *il, *ir;
    n = in_line(&il, &ir, n);
    const float *a = in == IN_RIGHT ? ir : il;
    const float *b2 = in == IN_LEFT ? il : ir;
    const float k = 1.0f / (float)n;
    for (int i = 0; i < n; i++) {
        float w = (float)(i + 1) * k;                        /* in: up to 1 on the last frame; out: down to 0 */
        if (out)
            w = 1.0f - w;
        l[i] += a[i] * w;
        if (r)
            r[i] += b2[i] * w;
    }
}

/* the source an edit's mark of pad q left, or -1: no mark (used once) */
static int in_mark(struct ins_bank *b, unsigned q, unsigned in, uint32_t now)
{
    const uint32_t mark = b->in_on[q];
    const int from = from_of(mark, now);
    if (from == (int)in && in) {                             /* the edit's store of the source has not come yet: the next block's */
        b->in_at[q] = now + IN_LOOK;
        return -1;
    }
    b->in_on[q] = 0;
    if (from >= 0) {
        b->sw_at[q] = now;
        b->in_from[q] = (uint8_t)from;
    }
    return from;
}

/* the insert's right side as its left one: it had one channel (its oscillator goes on without, insert_dsp.c) */
static void in_prime(struct ins_state *s)
{
    s->loop[1] = s->loop[0];
    s->tone[1] = s->tone[0];
    for (unsigned i = 0; i < 4; i++)
        s->cur[1][i] = s->cur[0][i];
    for (unsigned i = 0; i < INS_STAGES; i++)
        s->ap[1][i] = s->ap[0][i];
    if ((s->type & 7u) == INS_FLANGER)
        for (unsigned i = 0; i < INS_LINE; i++)
            s->line[1][i] = s->line[0][i];
}

/* Saturation's memory of a pad's mix (od.c: backup SRAM, a place per part of a pad, by the address of the part's
   Saturation). It comes after the insert, so it is made to follow here too: as above for the right side; and as the line
   goes from the pad's Sample part to its Clip / Slicer one, or back, its memory goes with it */
#define ENG_LAST_SEQ 0x12810u                                /* padfx.c pad0_of's way to the engine's pads */
#define PADS_VT      0x080d0890u
#define PAD_STEP     0x1390u
#define OD_CLIP      0xb8cu
#define OD_SAMPLE    (0xdc0u + 0x560u)
#define OD_SLOTS     32u
struct od_bank {
    uint32_t magic;
    struct od_slot {
        uint32_t obj;
        float mem[3][2];                                     /* hp_x, hp_y, lp: left, right */
    } slot[OD_SLOTS];
};
#define OD_BANK      ((volatile struct od_bank *)0x38800000u)
#define OD_MAGIC     0x4f445631u
static volatile struct od_slot *od_at(uint32_t obj)
{
    for (unsigned i = 0; i < OD_SLOTS; i++)
        if (OD_BANK->slot[i].obj == obj)
            return (volatile struct od_slot *)&OD_BANK->slot[i];
    return 0;
}
enum { OD_HERE, OD_MOVED = 1, OD_ONE = 2, OD_ADD = 4 };      /* od_follow: from the pad's other part; the right side starts from the
                                                                left's; to a part that sounds: on top of its own */
static __attribute__((noinline)) void od_follow(unsigned q, unsigned clip, unsigned how)
{
    const unsigned moved = how & OD_MOVED;
    uint32_t p = *(const uint32_t *)(ENGINE_PTR + ENG_LAST_SEQ);
    for (unsigned i = 0; i < 2; i++) {
        if ((p & 3u) || p - 0xc0000000u >= 0x4000000u - 0x15000u)
            return;
        p = *(const uint32_t *)(p + 0x10);
    }
    if ((p & 3u) || p - 0xc0000000u >= 0x4000000u - 0x15000u || *(const uint32_t *)p != PADS_VT || OD_BANK->magic != OD_MAGIC)
        return;
    p += ((q & 3u) * 4u + (q >> 2)) * PAD_STEP;
    const uint32_t obj = p + (clip ? OD_CLIP : OD_SAMPLE);
    volatile struct od_slot *to = od_at(obj), *was = to;
    if (moved) {
        was = od_at(p + (clip ? OD_SAMPLE : OD_CLIP));
        if (was && !to && (to = od_at(0)))
            to->obj = obj;                                   /* (its first block: od.c would start it from rest) */
    }
    for (unsigned i = 0; was && to && i < 3; i++) {
        float l = was->mem[i][0], r = how & OD_ONE ? l : was->mem[i][1];
        if (moved)
            was->mem[i][0] = was->mem[i][1] = 0.0f;
        if (how & OD_ADD) {
            l += to->mem[i][0];
            r += to->mem[i][1];
        }
        to->mem[i][0] = l;
        to->mem[i][1] = r;
    }
}

enum { TWO_ON, TWO_LAST, TWO_KEPT };                         /* in_two: In 1+2 is in it; ... for the last time; it was */
#define TWO_WAS  1u                                          /* ins_bank.two: the block two_at stands for was */
#define TWO_CLIP 2u                                          /* ... of the pad's Clip / Slicer part (else its Sample part) */
#define TWO_SAME 4u                                          /* ... and ended with the insert's left side on both */
#define TWO_HOLD 64u
#define IN_KEPT  0x40000000u                                 /* in_at of a block with the two kept: the next one is looked at too */
static inline uint32_t blocks_ago(uint32_t at, uint32_t now) /* (either way) */
{
    return now - at + IN_KEPT < 2u ? now - at + IN_KEPT : now - at;
}

/* pad q's mix with two channels, the second a copy of the first where it had one. 1: that is still to be done (in_copy) */
static int in_two(struct ins_bank *b, unsigned q, struct in_buf *buf, float **ch, uint32_t now, int how)
{
    struct ins_state *s = &b->st[q];
    const unsigned clip = in_clip(buf) ? TWO_CLIP : 0u, was = now - b->two_at[q] == 1u ? b->two[q] : 0u;
    const int one = !buf->stereo;
    unsigned mark;                                           /* the insert's right side: insert.h */
    if (was ? clip != (was & TWO_CLIP) : one && !((s->fade & PFX_FADE) && pfx_two(&b->set[q])))
        od_follow(q, clip, !was ? OD_HERE | OD_ONE : s->late ? OD_MOVED | OD_ADD : OD_MOVED);
    if (one) {
        buf->stereo = 1;
        ch[1] = buf->r;
    }
    if (!was) {
        mark = 0;                                            /* (an insert that starts here has nothing to remember) */
        if (one && (s->type & 7u)) {
            in_prime(s);
            mark = INS_COPY;
        }
    } else if (how != TWO_ON && one)
        mark = was & TWO_SAME ? INS_COPY : INS_NARROW;
    else
        mark = !(was & TWO_SAME) ? 0 : how == TWO_ON ? INS_JOIN : INS_START;
    if (mark && (b->set[q].type != INS_OFF || b->set[q].model))   /* (ins_render follows: insert.c process) */
        s->type |= (uint8_t)mark;
    b->two_at[q] = now;
    b->two[q] = (uint8_t)(TWO_WAS | clip | (mark == INS_COPY || mark == INS_NARROW ? TWO_SAME : 0u));
    if (how == TWO_LAST || !one)
        b->two_end[q] = one ? now + TWO_HOLD : now;
    return one;
}

static void in_copy(float *const *ch, int n)
{
#pragma GCC unroll 8
    for (int i = 0; i < n; i++)
        ch[1][i] = ch[0][i];
}

/* In 1+2 has gone, and the pad keeps two channels after this block */
static inline int in_kept(const struct ins_bank *b, unsigned q, uint32_t now)
{
    return b->two_end[q] - now - 1u < TWO_HOLD;
}

/* A clip has ended, and the pad's Sample part, which takes the line and the insert from it, sounds too (the pad was made a Sample
   pad meanwhile, and struck): those voices had no insert (in_other). They are let into it over the block, and what isn't in yet
   goes round it, through the scratch (insert_dsp.c ins_channels) */
#define XF_AT        (0x56800u + 0x3d100u)                   /* insert_dsp.c's */
static __attribute__((noinline)) void in_late(struct ins_bank *b, unsigned q, float *const *ch, int n)
{
    struct ins_state *s = &b->st[q];
    const struct ins_set *p = &b->set[q];
    float *d = (float *)((uint8_t *)b - INS_OFFSET + XF_AT);
    float any = 0.0f;
    for (int i = 0; i < n; i++)
        any += ch[0][i] * ch[0][i];
    if (!(any > 0.0f) || n > INS_XF_FRAMES)
        return;
    s->late = 1;                                             /* (od_follow's too: in_two) */
    if ((s->type & 7u) == INS_OFF || (s->type & 7u) != p->type || s->model != p->model || (s->fade & ~(PFX_FADE | SCR_FADE)))
        return;                                              /* no insert, or a switch of it in this block */
    const float k = 1.0f / (float)n;
    for (int i = 0; i < n; i++) {
        const float w = (float)(i + 1) * k, l = ch[0][i], r = ch[1] ? ch[1][i] : l;
        ch[0][i] = l * w;
        if (ch[1])
            ch[1][i] = r * w;
        d[i] = l - l * w;
        d[INS_XF_FRAMES + i] = r - r * w;
    }
    s->type |= INS_ONCE;                                     /* (ins_render follows: insert.c process) */
}

/* The line was in the pad's mix on the block before (ran: if it was at all), and this one is the first of the pad's parts to
   have it (or its end) in this block: the mix goes on from there. Two channels then, one now: they are faded together and kept
   for a while; one channel then, the clip has two now: the right side starts from the left; and all of it from the pad's
   other part, if the line was there */
static __attribute__((noinline)) void in_last(struct ins_bank *b, unsigned q, struct in_buf *buf, float **ch, int n, uint32_t now, int ran)
{
    struct ins_state *s = &b->st[q];
    const struct ins_set *p = &b->set[q];
    const int clip = in_clip(buf), moved = (now - b->clip_at[q] == 1u) != clip;
    if (clip)
        b->clip_at[q] = now;
    if (!in_samples(buf->r, n))
        return;
    s->late = 0;
    if (moved && !clip)
        in_late(b, q, ch, n);
    if (now - b->two_at[q] == 1u) {
        if (in_two(b, q, buf, ch, now, in_kept(b, q, now - 1u) ? TWO_KEPT : TWO_LAST))
            in_copy(ch, n);
    } else {
        const int two = clip && buf->stereo;
        if (ran && (two || moved))
            od_follow(q, clip, (two && !((s->fade & PFX_FADE) && pfx_two(p)) ? OD_ONE : 0) | (moved ? OD_MOVED : 0) | (s->late ? OD_ADD : 0));
        if (ran && two && ((s->type & 7u) == INS_PHASER || (s->type & 7u) == INS_FLANGER) && (s->type & 7u) == p->type) {
            in_prime(s);
            s->type |= INS_WIDEN;
        }
        if (two) {
            b->two_at[q] = b->two_end[q] = now;
            b->two[q] = TWO_WAS | TWO_CLIP;
        }
    }
    if (!(s->type & INS_ONCE))
        s->late = 0;
}

/* an edit went from one source, or Off, to another: over this block */
static __attribute__((noinline)) void in_swap(struct ins_bank *b, unsigned q, struct in_buf *buf, float **ch, int n, unsigned from,
                                              uint32_t now)
{
    const unsigned in = b->set[q].input;
    if ((from == IN_STEREO || in == IN_STEREO) && now != b->two_at[q] && in_two(b, q, buf, ch, now, in == IN_STEREO ? TWO_ON : TWO_LAST))
        in_copy(ch, n);                                      /* (it was the block's: in_last's) */
    if (from)
        in_fade(from, 1, ch, n);
    in_fade(in, 0, ch, n);
}

/* the pad's Sample part, whose Clip / Slicer part has had the line, and the insert with it, in this block: neither here */
static void in_other(struct ins_bank *b, unsigned q)
{
    b->st[q].late = 0;
    if (b->set[q].type != INS_OFF || b->set[q].model)        /* (ins_render follows: insert.c process) */
        b->st[q].type |= INS_ONCE;
}

/* In 1+2, and every block that fades the line out */
static __attribute__((noinline)) int in_rest(struct ins_bank *b, unsigned q, struct in_buf *buf, float **ch, int n, uint32_t now)
{
    volatile struct ins_set *p = &b->set[q];
    struct ins_state *s = &b->st[q];
    unsigned in = p->input;
    const uint32_t flip = s->fade & PFX_FADE ? PFX_AT : 0u;
    const int clip = in_clip(buf), other = !clip && now == b->clip_at[q];
    if ((in & 3u) && flip && pfx_ran(&b->set[q]))
        return 1;                                            /* the line has been through it this block (the pad's other part) */
    const int ran = blocks_ago((b->in_at[q] ^ flip) + in_base(buf), now) == 1u;   /* it went in on the block before */
    if (in & IN_FADING) {                                    /* with no source: IN_HELD, or an old mark (an edit's store, ins_refresh's
                                                                last, put PFX_LIVE back) */
        const int from = in & 3u ? from_of(b->in_on[q], now) : (int)IN_OFF;   /* (an on mark this block never used: gone with it) */
        in = from >= 0 ? (unsigned)from : ran ? in & 3u : IN_OFF;
        if (other)
            in_other(b, q);
        else {
            in_last(b, q, buf, ch, n, now, in != IN_OFF);
            if (in)
                in_fade(in, 1, ch, n);
        }
        if (!clip || ((p->input & 3u) && flip)) {            /* once: by the pad's last part */
            if (p->input & 3u)
                b->in_on[q] = 0;                             /* (the audio task: the app's cannot cut in) */
            p->input = now == b->two_at[q] && in_kept(b, q, now) ? IN_HELD : IN_OFF;
        }
        return 1;
    }
    if (other) {
        in_other(b, q);
        return 1;
    }
    if (!in_samples(buf->r, n))
        return 0;                                            /* (not a buffer of stock's: as before) */
    b->in_at[q] = (now + (clip ? IN_KEPT : 0u) - in_base(buf)) ^ flip;
    const int from = ran ? -1 : in_mark(b, q, IN_STEREO, now);
    const int move = clip || now - b->clip_at[q] == 1u;
    if (from >= 0) {
        if (move)
            in_last(b, q, buf, ch, n, now, from != IN_OFF);
        in_swap(b, q, buf, ch, n, (unsigned)from, now);
        return 1;
    }
    s->late = 0;
    if (clip)
        b->clip_at[q] = now;
    else if (move)
        in_late(b, q, ch, n);
    const int one = in_two(b, q, buf, ch, now, TWO_ON);
    if (!(s->type & INS_ONCE))
        s->late = 0;
    const float *il, *ir;
    float *l = ch[0], *r = ch[1];
    const int k = in_line(&il, &ir, n);
    if (k != n) {
        if (one)
            in_copy(ch, n);
        return !k;                                           /* nothing there, or a short block: add_input's */
    }
    if (one) {
#pragma GCC unroll 4
        for (int i = 0; i < n; i++) {
            const float x = l[i];
            l[i] = x + il[i];
            r[i] = x + ir[i];
        }
    } else {
#pragma GCC unroll 4
        for (int i = 0; i < n; i++) {
            l[i] += il[i];
            r[i] += ir[i];
        }
    }
    return 1;
}

/* In 1 or In 2, but where it went in on the block before, in the same part of the pad */
static __attribute__((noinline)) int in_one(struct ins_bank *b, unsigned q, struct in_buf *buf, float **ch, int n, uint32_t at)
{
    const uint32_t now = INS_AUDIO_BLOCKS, flip = b->st[q].fade & PFX_FADE ? PFX_AT : 0u, base = in_base(buf);
    const int clip = in_clip(buf);
    if (flip && pfx_ran(&b->set[q])) {
        b->in_at[q] = at;
        return 1;                                            /* the pad's Clip / Slicer part had it, and all that follows */
    }
    if (!clip && now == b->clip_at[q]) {                     /* the same */
        b->in_at[q] = at;
        in_other(b, q);
        return 1;
    }
    const uint32_t mine = (now + (clip ? IN_KEPT : 0u) - base) ^ flip;   /* (kept: the next block looks again) */
    int ran = blocks_ago((at ^ flip) + base, now) == 1u;
    ran |= from_of(b->in_on[q], now) > 0;
    b->in_at[q] = mine;
    const int from = in_mark(b, q, b->set[q].input, now);
    if (from != IN_STEREO || clip || now - b->clip_at[q] == 1u)
        in_last(b, q, buf, ch, n, now, ran);
    if (from >= 0)
        in_swap(b, q, buf, ch, n, (unsigned)from, now);
    if (now == b->two_at[q] && in_kept(b, q, now) && b->in_at[q] == mine)
        b->in_at[q] = (now + IN_KEPT - base) ^ flip;
    return from >= 0;                                        /* 0: not an edit's (the tick's: a project load, a boot): added whole,
                                                                as before, to the bit */
}

int ins_input(const struct ins_set *p, void *buf, float **ch, int n)
{
    uint8_t *m = master_block_b2();                          /* the pad's entry is in master.c's block (insert.c) */
    if (!m)
        return 0;
    struct ins_bank *b = (struct ins_bank *)(m + INS_OFFSET);
    const unsigned q = (unsigned)(p - b->set);               /* (one of the sixteen: insert.c process) */
    if (p->input > IN_RIGHT) {
        if (p->input == PFX_LIVE && (b->st[q].fade & PFX_FADE))
            return 1;                                        /* padfx_dsp.c's ring-out mark: no line to add */
        return in_rest(b, q, buf, ch, n, INS_AUDIO_BLOCKS);
    }
    const uint32_t here = INS_AUDIO_BLOCKS - (uint32_t)buf, at = b->in_at[q];
    b->in_at[q] = here;
    if (here - at == 1u)
        return 0;
    if ((b->st[q].fade & PFX_FADE) && here - (at ^ PFX_AT) == 1u) {
        b->in_at[q] = here ^ PFX_AT;
        return 0;
    }
    return in_one(b, q, buf, ch, n, at);
}

/* message 0x44's: pad `cell` is muted or not. The value is 0 or 1 (a clz shifted right by 5, @0x080a1d3a) */
static __attribute__((noinline)) int post_mute(void *bus, uint32_t cell, uint32_t id, int32_t value, int32_t a, int32_t b)
{
    int r = fw_post(bus, cell, id, value, a, b);
    mute(cell, value & 1);
    return r;
}

/* a post of an id of post_ours: what follows stock's, in a frame as small as it can be while that runs. Jumped to: the return
   address is ins_post_b2's caller's */
static int post_own(void *bus, uint32_t cell, uint32_t id, int32_t value, int32_t a, int32_t b)
{
    const uint32_t which = id & 0xffffu;
    if (which == P_PGM || which == P_PGMCH) {                /* Tools' PGM Out / PGM Ch: the project's, not the engine's */
        pgm_set(which, value);
        return 1;
    }
    if (which == P_REVERSE)
        return rv_post(bus, cell, id, value, a, b);         /* (its sounding notes turn too) */
    if (which == P_MUTE && ((uint32_t)__builtin_return_address(0) & ~1u) == MUTE_RET)
        return post_mute(bus, cell, id, value, a, b);
    int r = fw_post(bus, cell, id, value, a, b);
    if (which >= P_STRETCH)
        which == P_CREV ? rv_row(cell, value) : refresh(cell, which);
    if (spd_id(which) || which == P_STRETCH)
        spd_edit(cell, which, value);                        /* clipspd_ui.c: Clip Speed, Texture */
    return r;
}

/* the settings that have something of ours before stock's post, after it (refresh's among them) or instead of it: a bit each,
   by id */
#define FROM(w, id)   ((id) >> 5 < (w) ? ~0u : (id) >> 5 > (w) ? 0u : ~0u << ((id) & 31u))    /* word w's ids from `id` on */
#define SPAN(w, a, b) (FROM(w, a) & ~FROM(w, (b) + 1u))
#define ONE(w, id)    SPAN(w, id, id)
#define OURS(w)       (ONE(w, P_CSPEED) | ONE(w, P_MUTE) | ONE(w, P_REVERSE) | ONE(w, P_TXSIZE) | ONE(w, P_PGM) | ONE(w, P_PGMCH) | \
                       ONE(w, P_TXSCAT) | ONE(w, P_STRETCH) | SPAN(w, P_INS_TR, P_INS_TR + 6) | ONE(w, P_CREV) | \
                       SPAN(w, P_LFO, P_LFO + 7) | SPAN(w, P_INS, P_INS_MIX) | SPAN(w, P_INS_GATE, P_INS_IN))
static const uint32_t post_ours[] = {
    OURS(0), OURS(1), OURS(2), OURS(3), OURS(4), OURS(5), OURS(6), OURS(7), OURS(8), OURS(9), OURS(10), OURS(11), OURS(12), OURS(13), OURS(14)};
_Static_assert(sizeof post_ours / 4 == (P_INS_IN >> 5) + 1, "P_INS_IN is the last of them");

/* bank 2 half of insert_thunk.S ins_post: FUN_0804c59c's arguments, the last two on the stack as the caller left them (the
   app's set @0x0809fbe2, or message 0x44 @0x080a1d5e). Every step of a turned knob comes here, so a setting that has nothing of
   ours goes on to stock's post with 16 instructions, every register and the stack as they came (test_livebench.py's edit:filter) */
__attribute__((naked)) int ins_post_b2(void *bus __attribute__((unused)), uint32_t cell __attribute__((unused)), uint32_t id __attribute__((unused)),
                                       int32_t value __attribute__((unused)), int32_t a __attribute__((unused)), int32_t b __attribute__((unused)))
{
    __asm__("uxth   r12, r2\n\t"
            "cmp.w  r12, %[ids]\n\t"
            "bhs    1f\n\t"
            "push   {r3, r4}\n\t"
            "movw   r3, #:lower16:%c[ours]\n\t"
            "movt   r3, #:upper16:%c[ours]\n\t"
            "lsr.w  r4, r12, #5\n\t"
            "ldr.w  r3, [r3, r4, lsl #2]\n\t"
            "and    r4, r12, #31\n\t"
            "lsrs   r3, r4\n\t"
            "lsls   r3, r3, #31\n\t"                       /* its bit: N, which pop leaves as it is */
            "pop    {r3, r4}\n\t"
            "bmi.w  %c[own]\n"
            "1: movw r12, #:lower16:%c[post]\n\t"
            "movt   r12, #:upper16:%c[post]\n\t"
            "bx     r12\n\t"
            :: [ids] "i" (sizeof post_ours * 8u), [ours] "i" (post_ours), [own] "i" (post_own), [post] "i" (FN(0x0804c59cu)));
}
