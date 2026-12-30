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
#include "insert.h"
#include "padfx_dsp.h"
#include "lfo.h"
#include "stretch.h"
#include "pgm.h"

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
    uint8_t in_rsv[16];                                      /* (unused) */
    uint32_t in_on[16];                                      /* 2.6: an edit switched the input on (IN_ON_KEY | block) */
    uint32_t in_at[16];                                      /* 2.6: ins_input's (the whole count: no wrap to alias) */
};
#define IN_ON_KEY    0x494e0000u                             /* the mark's high half: SDRAM as it powers up is not one */
#define IN_ON_BLOCKS 16u                                     /* a mark older than this is stale: not faded */

/* an edit (ins_refresh, mute) switches pad q's input on: its first block fades it in (ins_input). Stored before the
   input byte, so the audio never sees the input on without its mark */
static void in_on(struct ins_bank *b, unsigned q)
{
    ((volatile uint32_t *)b->in_on)[q] = IN_ON_KEY | (uint16_t)INS_AUDIO_BLOCKS;
}
_Static_assert(__builtin_offsetof(struct ins_bank, set[1].fx34) == INS_FX34_AT(1), "insert.c's bank");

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
       switched on while off: in_on's mark fades it in */
    if (in && !(v.input & 3u))
        in_on(b, q);
    if (in || v.input != PFX_LIVE)                           /* (padfx_dsp.c's ring-out mark stays while no source is on) */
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
        in_on(b, q);                                         /* unmuted: the line fades in (ins_input) */
    if (in || p->input != PFX_LIVE)
        p->input = (uint8_t)in;
}

/* insert.c process, with bank 2 live, before its add_input: the two blocks where the pad's live input is faded (2.6;
   it was a step both ways, a click whenever the input carries signal). The first block it goes in after an edit
   switched it on (Input switched on, the pad unmuted: in_on's mark) fades it in, 0 -> 1 over the block; switched on
   by the tick (a project load) it goes in whole, as before; after an Off edit (ins_refresh's IN_FADING mark) the next block
   fades out what played on the block before, 1 -> 0, and the mark is taken off (the tick writes Off from then on).
   1 = this block is done here; 0 = every other block: add_input adds it, as before (to the bit, the same work).
   in_at[q]: the block it last went in (32 bits: 8 aliased after 256 k + 1 blocks off). The bus is read with
   add_input's own checks. */
#define ENGINE_PTR   (*(const volatile uint32_t *)(0x2400a9c0u + 0x9a74u))     /* insert.c's */
#define INPUT_BUS_AT (0x128e0u + 0x1583cu)
struct in_buf {                                              /* insert.c struct fw_buf */
    int32_t cap, len;
    float *l, *r;
    uint8_t silent, stereo;
};
static int in_samples(const float *p, int n)                 /* insert.c samples_at */
{
    uint32_t a = (uint32_t)p, end = a + 4u * (uint32_t)n;
    return !(a & 3u) && ((a >= 0x20000000u && end <= 0x20020000u) || (a >= 0x24000000u && end <= 0x24080000u)
                         || (a >= 0xc0000000u && end <= 0xc4000000u));
}
int ins_input(const struct ins_set *p, float *l, float *r, int n)
{
    uint8_t *m = master_block_b2();                          /* the pad's entry is in master.c's block (insert.c) */
    if (!m)
        return 0;
    struct ins_bank *b = (struct ins_bank *)(m + INS_OFFSET);
    unsigned q = (unsigned)(p - b->set), in = p->input, out = in & IN_FADING;
    if (q >= 16u)
        return 0;
    const uint32_t now = INS_AUDIO_BLOCKS, at = b->in_at[q];
    int ran = now - at == 1u;                                /* it went in on the block before (never so on a pad with a filter
                                                                or a delay of its own, PFX_AT: asked for below) */
    if (out) {
        if (!(in & 3u)) {                                    /* that one's ring-out mark, PFX_LIVE: no line to add */
            if (!(b->st[q].fade & PFX_FADE))                 /* (over: an edit's store, ins_refresh's last, put the mark back) */
                ((volatile struct ins_set *)&b->set[q])->input = IN_OFF;
            return 1;
        }
        if (b->st[q].fade & PFX_FADE) {
            if (pfx_ran(p))
                return 1;                                    /* the line has been through it this block (the pad's other part) */
            ran = now - (at ^ PFX_AT) == 1u;
        }
        ((volatile struct ins_set *)&b->set[q])->input = IN_OFF;   /* once (the audio task: the app's cannot cut in) */
        b->in_on[q] = 0;                                     /* (an on mark this block never used: gone with it) */
        if (!ran)
            return 1;
        in &= 3u;
    } else {
        b->in_at[q] = now;
        if (ran)
            return 0;
        if (b->st[q].fade & PFX_FADE) {
            const int gone = pfx_ran(p);                     /* (as above) */
            b->in_at[q] = gone ? at : now ^ PFX_AT;
            if (gone)
                return 1;
            if (now - (at ^ PFX_AT) == 1u)
                return 0;
        }
        const uint32_t mark = b->in_on[q];
        b->in_on[q] = 0;                                     /* used once */
        if ((mark & 0xffff0000u) != IN_ON_KEY || (uint16_t)((uint16_t)INS_AUDIO_BLOCKS - (uint16_t)mark) > IN_ON_BLOCKS)
            return 0;                                        /* not an edit's (the tick's: a project load, a boot):
                                                                added whole, as before, to the bit */
    }
    uint32_t engine = ENGINE_PTR;
    if ((engine & 3u) || engine < 0x24000000u || engine >= 0x24080000u - INPUT_BUS_AT - sizeof(struct in_buf))
        return 1;
    const volatile struct in_buf *bus = (const volatile struct in_buf *)(engine + INPUT_BUS_AT);
    int bn = bus->len ? bus->len : bus->cap;
    const float *il = bus->l, *ir = bus->stereo ? bus->r : il;
    if (bus->silent || bn <= 0 || bn > 1024 || !in_samples(il, bn) || !in_samples(ir, bn))
        return 1;
    if (bn < n)
        n = bn;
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
    return 1;
}

/* bank 2 half of insert_thunk.S ins_post: FUN_0804c59c's arguments, the last two on the stack as the caller left
   them (the app's set @0x0809fbe2, or message 0x44 @0x080a1d5e) */
int ins_post_b2(void *bus, uint32_t cell, uint32_t id, int32_t value, int32_t a, int32_t b)
{
    /* what follows stock's post, worked out before it, so the frame held while it runs stays as small as it was */
    uint32_t todo = id & 0xffffu;
    if (todo == P_PGM || todo == P_PGMCH) {                  /* Tools' PGM Out / PGM Ch: the project's, not the engine's */
        pgm_set(todo, value);
        return 1;
    }
    if (todo == P_REVERSE)
        return rv_post(bus, cell, id, value, a, b);         /* (its sounding notes turn too) */
    if (todo == P_MUTE && ((uint32_t)__builtin_return_address(0) & ~1u) == MUTE_RET)
        todo = 0x10000u | ((uint32_t)value & 1u);           /* (that value is 0 or 1: a clz shifted right by 5, @0x080a1d3a) */
    int r = fw_post(bus, cell, id, value, a, b);
    if (todo >= P_STRETCH && todo <= P_INS_IN)               /* 0x14c .. 0x1c7: every id of ours is in there */
        todo == P_CREV ? rv_row(cell, value) : refresh(cell, todo);
    else if (todo >> 16)
        mute(cell, (int32_t)(todo & 1u));
    return r;
}
