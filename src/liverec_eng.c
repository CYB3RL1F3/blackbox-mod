/*
 * LIVE REC's take engine (liverec.h). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2: reached only from
 * bank 2 (seqsrc.c's tick and slot setups, fxsend.c's send mixes, wavetable_b2.c's frame and file hooks, seqpage.c and
 * liverec_ui.c / liverec_xml.c); without bank 2 an LREC slot does nothing.
 *
 * REC (audio task, lr_tick from seqsrc_tick, before the engine's control tick where the sequencer runs). Stock's
 * record flags on the engine (FUN_080524cc: + 0x38 playing, + 0x143 recording, + 0x144 the other record state, + 0x128d4
 * the REC button held): playing, + 0x143 rising arms a take; stopped, the held flag rising arms it (+ 0x144 set: busy,
 * no take). Armed, the take starts at the next pass start of the longest playing loop (the longest sequence playing,
 * lowest cell on a tie; none playing with the clock running: a bar of 3840 ticks): its clock, its loop L and its start
 * are frozen there. REC again (a + 0x143 edge while playing), + 0x144 rising: the take ends at the end of the current
 * pass. The end of the 2nd pass ends it as well, and turns stock's note recording off through stock's own REC press
 * (FUN_080524cc, its one caller 0x0804cfc2 is this same audio task's FUN_0804cb1c; the held byte is put back). STOP
 * ends it at once (the passes begun). A project load cancels it.
 *
 * CAPTURE. Every block of the take, each LREC lane's HAND: a pad parameter's knob entry plus its MIDI CC slots, summed
 * in stock's order (FUN_0806fb30: vfma over the active entries in index order), read from the pad's own copy of the
 * parameter; a send's gain as stock mixes it (fxsend.c, 0 while stock does not mix it). The first change against the
 * take's start touches the lane: it is recorded {pos, hand} at every change from there on (the lane is silent, the
 * hand heard); a lane never touched keeps its take. Commit: a touched lane's buffer swaps with its old one.
 *
 * PLAYBACK. pos = (now - start) mod (loops x L) in the take's clock; the last event at or before pos is the recorded
 * hand h. Pads: the lane is a source object (+ 4) on the LREC slot (attached once a take is committed: before that the
 * slot has no source, so a gated parameter stays off the every-block path), its value v chosen so that the evaluator's
 * sum of the hand entries and v gives h bit for bit (Amount 100 %). Sends: the recorded gain replaces stock's (0: not
 * mixed). A manual change of the hand (knob, touch, CC) mutes the lane until the next pass start of its loop.
 *
 * COPIES (GUI task, lr_frame). Stock's pad PASTE copies the slot records, so the pasted pad's slot holds the original's
 * code. One cell a frame is looked at (every cell every frame while a take is armed or recording or the take state has
 * just changed, and every cell before a Clear: lr_frame): such a slot gets a lane of its own with the same take (copied
 * field by field, checked against the original's serial), its slot the new code, and its setup is sent again through
 * stock's slot write (FUN_0809a5ac) so it plays at once; from then on a Clear, a new take or a change of either slot
 * leaves the other alone. With no free lane the copy stays on the original's (it plays nothing and reads "No lane"); if the original's
 * slot lets go of it first, the lane goes over to the copy, take and all.
 */
#include <stdint.h>
#include "liverec.h"

#define FN(addr) ((addr) | 1u)
typedef void (*attach_fn)(float amount, void *param, const void *source, int slot);
typedef void (*setup_fn)(uint8_t *pad, uint8_t *cmd);
typedef void (*steplen_fn)(int64_t *out, const uint8_t *seq);
typedef float (*eval_fn)(uint8_t *param);
typedef void (*recpress_fn)(uint8_t *engine, int pressed);
typedef uint32_t (*perm_alloc_fn)(uint32_t bytes, int one);
#define fw_attach     ((attach_fn)FN(0x0806fcd4))     /* a source onto a parameter's slot (slot <= 2) */
#define fw_setup      ((setup_fn)FN(0x08056810))      /* a Sample / Multi pad's slot setup (its list) */
#define fw_setup_b    ((setup_fn)FN(0x08067018))      /* a Clip / Slicer pad's */
#define fw_fx_setup   ((setup_fn)FN(0x080519e0))      /* the engine's, for a delay / reverb cell */
#define fw_step_ticks ((steplen_fn)FN(0x0805cac0))    /* a sequence's step in ticks */
#define fw_eval       ((eval_fn)FN(0x0806fb30))       /* a parameter's sum */
#define fw_rec_press  ((recpress_fn)FN(0x080524cc))   /* stock's REC press */
#define fw_perm_alloc ((perm_alloc_fn)FN(0x0804436c))
#define fw_crit_in    ((void (*)(void))0x08087fd9u)   /* vPortEnterCritical */
#define fw_crit_out   ((void (*)(void))0x08088025u)   /* vPortExitCritical */

#define HEAP_TOP      (*(volatile uint32_t *)0x24000088u)
#define PERM_LOW      (*(volatile uint32_t *)0x2400008cu)
#define AUDIO_BLOCKS  (*(volatile uint32_t *)0x2400a58cu)
#define RCC_AHB4ENR   (*(volatile uint32_t *)0x580244e0u)
#define BKPRAMEN      (1u << 28)
#define DMB()         __asm__ volatile("dmb" ::: "memory")

/* the engine (FUN_08053164's r0, FUN_080524cc's r0: the same [r4 + 0xa74] in FUN_0804cb1c) */
#define E_TICK        0x30            /* int64: the clock's raw tick (FUN_08069c38), the previous block's here */
#define E_PLAY        0x38
#define E_REC         0x143
#define E_REC2        0x144
#define E_HELD        0x128d4

/* seqfix.c's clock slots: each playing sequence's grooved "now", one per cell, written by the audio task */
struct lr_clk {
    uint32_t magic;
    struct {
        const uint8_t *seq;
        int64_t now;
    } slot[17];
};
#define CLK           ((const volatile struct lr_clk *)0x38800700u)
#define CLK_MAGIC     0x53514332u
#define SEQ_PLAYING   0xc20u          /* -> the playing pattern state */
#define PAT_BASE      0x38u           /* int64: this pass's loop start */
#define SEQ_STEPS     0x278u          /* the Step Count's parameter (its sum: + 512 x steps) */

/* pads */
#define PAD_ID        0x18
#define PAD_VOICES    0x24            /* -> the voice pool: 32 voices of 0x540 */
#define PAD_LIST      0x4ec
#define PAD_COUNT     0x54c
#define VOICE_SIZE    0x540u
#define VOICES        32u
#define SRC_VELOCITY  0xd
#define LAYER_STEP    0x410
#define P_FX1         0xd9
#define P_FX3         0x14e
#define APP_PADS      (0x24020088u + 0x1840u)
#define CELL_MODS     0x10

/* ---- the engine's private state ---- */
struct lre {                          /* lr_state.eng: audio task */
    uint32_t att;                     /* lanes attached to a parameter (their source pointer is in it) */
    uint32_t touch;                   /* lanes recorded in this take */
    int64_t tstart;                   /* the take's start in its clock */
    uint32_t len;                     /* its loop L */
    uint32_t cpat, cbase;             /* armed: the candidate's pattern and its pass start (low word) */
    uint8_t seeded, prev, cand, tgen; /* prev: bit 0 + 0x143, 1 held, 2 playing, 3 + 0x144; cand: 0xff none */
    const uint8_t *engine;            /* the engine, for the bar clock in the send mixes */
};
_Static_assert(sizeof(struct lre) <= sizeof(((struct lr_state *)0)->eng), "struct lre fits lr_state.eng");
#define F_REC 1u
#define F_HELD 2u
#define F_PLAY 4u
#define F_REC2 8u

enum { K_NONE, K_A, K_B, K_SEND };
struct lle {                          /* lr_lane.eng: audio task */
    int64_t anchor;                   /* playback: now - anchor is the take's position (0 .. loops x len - 1) */
    union {
        struct {
            uint8_t *pad;             /* the engine pad */
            uint8_t *par[2];          /* the parameter (class A: the pad's own copy; class B: both layers) */
            float amt;                /* the LREC slot's Amount x 0.001 */
            const uint8_t *orig[2][4];   /* playing: the hand entries' own sources, per layer (`zero` there) */
        } p;
        struct {
            float sh;                 /* the gain stock last mixed the send at (FL_MIX: in the block before) ... */
            uint32_t snow;            /* ... the take's clock then (low word) */
        } s;
    } u;
    float href;                       /* the hand the take plays against (a change: manual) */
    float hcap;                       /* recording: the hand at the take's start, then the last captured */
    uint16_t cur;                     /* the playback cursor */
    uint16_t cbuf, ccount, cbytes;    /* recording: its buffer, events, encoded bytes */
    uint16_t voff;                    /* class A: the voice's parameter offset */
    uint16_t sowner, starget;         /* the identity the engine's setup saw */
    uint8_t sslot, kind, sb, fl;      /* fl: FL_HREF href set */
    uint8_t lastk, swp, tgen, _r;     /* lastk: the pass playing (0 / 1); swp: the entries holding `zero` (bit j) */
};
_Static_assert(sizeof(struct lle) <= sizeof(((struct lr_lane *)0)->eng), "struct lle fits lr_lane.eng");
#define FL_HREF 1u
#define FL_MIX 2u                     /* a send: its mix ran since the last tick */
#define FL_RESUME 4u                  /* a slot setup took the playing take off for stock's setup (lr_setup_end) */
#define ANCHOR_NONE ((int64_t)1 << 62)   /* lle.anchor of a take the engine has not played yet (a loaded or a copied
                                         one): no clock is that far, so play() anchors it from the take's own start */

/* a take written into a lane by the GUI or the disk task (lr_lane_load, a copy): the lane is free and in no mask, so
   the audio task does not look at its own fields; the take plays from its start, against the hand of its first block */
static void lle_fresh(struct lle *e)
{
    e->anchor = ANCHOR_NONE;
    e->cur = 0;
    e->lastk = 0;
    e->fl = 0;
    e->kind = K_NONE;
}

uint8_t *j3_block_b2(void);           /* padshape.c */

/* the tick's gate: a u16 in fxsend.c's struct fxs (its spare + 14, within one load's reach of the J3 block), not 0 while
   any lane is in use (set after `used` by the GUI / disk task, cleared by the audio task once `used` is 0) */
#define LR_GATE(j3)   (*(volatile uint16_t *)((j3) + J3_FXS + 14))

static inline struct lre *lre_of(struct lr_state *st) { return (struct lre *)(void *)st->eng; }
static inline struct lle *lle_of(struct lr_lane *l) { return (struct lle *)(void *)l->eng; }

/* ---- any task ---- */
struct lr_state *lr_state(void)
{
    uint8_t *j = j3_block_b2();
    return j ? (struct lr_state *)(j + J3_LREC) : 0;
}

static struct lr_pool *pool_ok(const struct lr_state *st)
{
    struct lr_pool *p = st->pool;
    return p && p->magic == LR_POOL_MAGIC ? p : 0;
}

struct lr_pool *lr_pool(int create)
{
    struct lr_state *st = lr_state();
    if (!st)
        return 0;
    struct lr_pool *p = pool_ok(st);
    if (p || !create)
        return p;
    uint32_t need = sizeof(struct lr_pool), mem = 0;
    fw_crit_in();
    if (HEAP_TOP > PERM_LOW && HEAP_TOP - PERM_LOW >= need + 16u + LR_MARGIN)
        mem = fw_perm_alloc(need, 1);
    fw_crit_out();
    if (!mem)
        return 0;
    for (uint32_t i = 0; i < need; i += 4)
        *(volatile uint32_t *)(mem + i) = 0;
    p = (struct lr_pool *)mem;
    for (unsigned k = 0; k < LR_LANES; k++) {
        p->lane[k].tag = LR_LANE_TAG | k;
        p->lane[k].buf = (uint16_t)k;
    }
    p->bytes = need;
    p->_r[0] = st->loads;             /* the screens' side: the loads it has seen */
    p->magic = LR_POOL_MAGIC;
    DMB();
    st->pool = p;
    return p;
}

struct lr_lane *lr_lane_of(uint32_t code)
{
    if (!LR_IS_SRC(code) || LR_LANE(code) >= LR_LANES)
        return 0;
    struct lr_state *st = lr_state();
    struct lr_pool *p = st ? pool_ok(st) : 0;
    if (!p)
        return 0;
    struct lr_lane *l = &p->lane[LR_LANE(code)];
    return l->bound != LR_FREE && l->gen == LR_GEN(code) ? l : 0;
}

/* ---- time ---- */
static uint32_t mod_u64(uint64_t x, uint32_t m)
{
    if (!(x >> 32))
        return (uint32_t)x % m;
    uint64_t r = 0;
    for (int i = 63; i >= 0; i--) {
        r = r << 1 | (x >> i & 1u);
        if (r >= m)
            r -= m;
    }
    return (uint32_t)r;
}

static uint32_t mod_s64(int64_t x, uint32_t m)   /* floor mod */
{
    if (x >= 0)
        return mod_u64((uint64_t)x, m);
    uint32_t r = mod_u64((uint64_t)-x, m);
    return r ? m - r : 0;
}

static int seq_playing(const uint8_t *seq)
{
    return seq[0x58] && seq[0x30] && !seq[0x60];   /* FUN_0805d8c4's own test before it calls the player */
}

/* clock `bind`'s now (the previous block's in the tick); 0: not playing */
static int clk_now(unsigned bind, const uint8_t *engine, int64_t *now)
{
    if (!engine || !engine[E_PLAY])
        return 0;                     /* transport stopped */
    if (bind == LR_BAR) {
        *now = *(const int64_t *)(engine + E_TICK);
        return 1;
    }
    if (bind >= 16u || !(RCC_AHB4ENR & BKPRAMEN) || CLK->magic != CLK_MAGIC)
        return 0;
    const uint8_t *seq = CLK->slot[bind].seq;
    if (!seq || !seq_playing(seq))
        return 0;
    *now = CLK->slot[bind].now;
    return 1;
}

/* a sequence's loop in ticks: Step Count (0x0805dd00..0x0805dd2e: clamp(int(fma(sum, 512, steps)), 1, 512)) x its
   step (FUN_0805cac0); 0 if unusable */
static uint32_t loop_len(uint8_t *seq)
{
    const uint8_t *pat = *(uint8_t *const *)(seq + SEQ_PLAYING);
    if (!pat)
        return 0;
    float s = fw_eval(seq + SEQ_STEPS);
    int n = (int)__builtin_fmaf(s, 512.0f, (float)*(const int32_t *)(pat + 4));
    n = n > 512 ? 512 : n < 1 ? 1 : n;
    int64_t step = 0;
    fw_step_ticks(&step, seq);
    if (step < 1 || step > 0x3fffff)
        return 0;
    uint64_t L = (uint64_t)step * (uint32_t)n;
    return L < 0x40000000u ? (uint32_t)L : 0;
}

/* ---- the hand ---- */
static inline int same(float a, float b) { return lr_fbits(a) == lr_fbits(b); }

/* A take plays by taking the hand out of the sum: the parameter's knob entry and its CC entries get `zero` as their
   source (their own kept in orig[]), the lane's entry gives h. The evaluator (FUN_0806fb30: vfma over the active entries
   in index order, from 0) then gives exactly h, the other sources (LFO, SEQ, ENV, ...) added on top as live; a voice
   started meanwhile copies the parameter (FUN_0805623c) with `zero` in it. Any manual change gives the entries back. */
static const uint32_t zero[2];

/* the hand: the knob entry and the CC entries summed as the evaluator does, from their own sources */
static float hand_of(const uint8_t *par, unsigned ccmask, unsigned swp, const uint8_t *const *orig)
{
    unsigned n = *(const uint32_t *)(par + 0x24);
    float acc = 0.0f;
    for (unsigned i = 0; i < n && i < 4; i++) {
        unsigned j = par[0x20 + i];
        if (j == 0 || (j <= 3u && (ccmask >> (j - 1u) & 1u))) {
            const float *ent = (const float *)(par + 8u * j);
            const float *src = (swp >> j & 1u) ? (const float *)orig[j] : *(const float *const *)ent;
            acc = __builtin_fmaf(ent[1], src[1], acc);
        }
    }
    return acc;
}

static float lane_hand0(const struct lr_lane *l, const struct lle *e)
{
    return hand_of(e->u.p.par[0], l->ccmask & ~(1u << e->sslot), e->swp, e->u.p.orig[0]);
}

static int is_send(unsigned target)
{
    return target - P_FX1 < 2u || target - P_FX3 < 2u;
}

/* the lane's hand now (pads: layer 0); 0: none known */
static int lane_hand(const struct lr_lane *l, const struct lle *e, unsigned mixed, float *h, uint32_t *snow)
{
    if (e->kind == K_A || e->kind == K_B) {
        *h = lane_hand0(l, e);
        return 1;
    }
    if (is_send(l->target)) {
        if (e->kind == K_SEND && mixed) {
            *h = e->u.s.sh;
            *snow = e->u.s.snow;      /* the take's clock as the mix saw it */
            return 2;
        }
        *h = 0.0f;                    /* stock did not mix it: closed */
        return 1;
    }
    return 0;
}

/* ---- attach ---- */
static void pad_mode(struct lr_lane *l, struct lle *e, int on);

static void attach(struct lre *g, unsigned k, struct lr_lane *l, struct lle *e, int on)
{
    uint32_t bit = 1u << k;
    if (e->kind == K_A || e->kind == K_B) {
        if (!on) {
            pad_mode(l, e, 0);
            l->value = 0.0f;
        }
        const void *src = on ? (const void *)l : 0;
        float amt = on ? e->u.p.amt : 0.0f;
        fw_attach(amt, e->u.p.par[0], src, e->sslot);
        if (e->kind == K_B)
            fw_attach(amt, e->u.p.par[1], src, e->sslot);
        else {                        /* the voices sounding now: FUN_0805623c copied the old source into each */
            uint8_t *pool = *(uint8_t **)(e->u.p.pad + PAD_VOICES);
            uint32_t id = *(const uint32_t *)(e->u.p.pad + PAD_ID);
            for (unsigned v = 0; pool && v < VOICES; v++) {
                uint8_t *vc = pool + v * VOICE_SIZE;
                if (*(const uint32_t *)(vc + 4) == id && vc[0x2c])
                    fw_attach(amt, vc + e->voff, src, e->sslot);
            }
        }
    }
    g->att = on ? g->att | bit : g->att & ~bit;
}

static void lane_free(struct lr_lane *l)
{
    l->bound = LR_FREE;
    l->gen = (uint8_t)((l->gen + 1u) & 0x7fu);   /* the code's 7 bits (LR_GEN) */
    l->take = LR_EMPTY;
    l->count = 0;
    l->ui = 0;
    l->value = 0.0f;
    l->serial++;
}

/* ---- the take ---- */
static void phase_set(struct lr_state *st, unsigned ph)
{
    st->phase = (uint8_t)ph;
    st->serial++;
}

static void cancel(struct lr_state *st, struct lr_pool *p)
{
    struct lre *g = lre_of(st);
    for (uint32_t m = g->touch; m; m &= m - 1u)
        p->lane[__builtin_ctz(m)].ui &= (uint8_t)~(LR_U_TOUCHED | LR_U_FULL);
    g->touch = 0;
    st->progress = 0;
    phase_set(st, LR_P_IDLE);
}

static void commit(struct lr_state *st, struct lr_pool *p, unsigned loops)
{
    struct lre *g = lre_of(st);
    uint32_t T = loops * g->len, start = mod_s64(g->tstart, T);
    for (uint32_t m = g->touch; m; m &= m - 1u) {
        unsigned k = (unsigned)__builtin_ctz(m);
        struct lr_lane *l = &p->lane[k];
        struct lle *e = lle_of(l);
        l->ui &= (uint8_t)~(LR_U_TOUCHED | LR_U_FULL | LR_U_MUTED);
        if (l->bound != LR_BOUND || l->gen != e->tgen)
            continue;                 /* freed meanwhile: its capture goes */
        const struct lr_ev *ev = lr_buf(p, e->cbuf);
        unsigned n = e->ccount;
        while (n > 1u && ev[n - 1u].pos >= T)
            n--;
        l->take = LR_EMPTY;           /* off for the screens and the save while it changes */
        DMB();
        uint16_t old = l->buf;            /* the old take's buffer becomes a spare (none if it was its own) */
        l->buf = e->cbuf;
        e->cbuf = old;
        l->count = (uint16_t)n;
        l->loops = (uint8_t)loops;
        l->bind = st->bind;
        l->len = g->len;
        l->start = start;
        e->anchor = g->tstart;
        e->cur = 0;
        e->lastk = 0;
        e->fl &= (uint8_t)~FL_HREF;
        DMB();
        l->take = LR_TAKE;
        l->serial++;
    }
    g->touch = 0;
    st->progress = 0;
    phase_set(st, LR_P_IDLE);
}

/* a buffer nobody holds (the spares: one per lane always, LR_SPARE more), 0xffff none */
static unsigned spare(const struct lr_pool *p, uint32_t touch)
{
    uint32_t held = 0;
    for (unsigned k = 0; k < LR_LANES; k++) {
        held |= 1u << (p->lane[k].buf < LR_BUFS ? p->lane[k].buf : 0u);
        if (touch >> k & 1u)
            held |= 1u << lle_of((struct lr_lane *)&p->lane[k])->cbuf;
    }
    for (unsigned b = 0; b < LR_BUFS; b++)
        if (!(held >> b & 1u))
            return b;
    return 0xffffu;
}

static void append(struct lr_pool *p, struct lr_lane *l, struct lle *e, uint32_t pos, float h)
{
    struct lr_ev *ev = lr_buf(p, e->cbuf);
    unsigned n = e->ccount;
    if (n && pos < ev[n - 1u].pos)
        pos = ev[n - 1u].pos;         /* the take's clock stepped back (Swing / Groove changed mid-take moves groove.c's
                                         straight "now" back): positions never fall, the later value wins there */
    if (n && ev[n - 1u].pos == pos) {   /* two values at one position: the later one */
        const struct lr_ev *pv = n > 1u ? &ev[n - 2u] : 0;
        e->cbytes = (uint16_t)(e->cbytes - lr_ev_bytes(pv, &ev[n - 1u]));
        ev[n - 1u].h = h;
        e->cbytes = (uint16_t)(e->cbytes + lr_ev_bytes(pv, &ev[n - 1u]));
        return;
    }
    struct lr_ev x;
    x.pos = pos;
    x.h = h;
    unsigned b = lr_ev_bytes(n ? &ev[n - 1u] : 0, &x);
    if (n >= LR_CAP || e->cbytes + b > LR_RAW_MAX - LR_RAW_HEAD) {
        l->ui |= LR_U_FULL;           /* kept up to here */
        return;
    }
    ev[n].pos = pos;
    ev[n].h = h;
    e->ccount = (uint16_t)(n + 1u);
    e->cbytes = (uint16_t)(e->cbytes + b);
}

/* the take: record lane k's hand at take position pos */
static void capture(struct lr_state *st, struct lr_pool *p, unsigned k, struct lr_lane *l, struct lle *e, float h,
                    uint32_t pos)
{
    struct lre *g = lre_of(st);
    if (!(g->touch >> k & 1u)) {
        if (same(h, e->hcap))
            return;
        unsigned b = l->take == LR_TAKE ? spare(p, g->touch) : l->buf;   /* no take: its own buffer */
        if (b == 0xffffu) {
            l->ui |= LR_U_FULL;       /* no buffer: this lane keeps its take */
            e->hcap = h;
            return;
        }
        e->cbuf = (uint16_t)b;
        e->ccount = 0;
        e->cbytes = 0;
        e->tgen = l->gen;
        g->touch |= 1u << k;
        l->ui = (uint8_t)((l->ui & ~(LR_U_PLAYING | LR_U_MUTED | LR_U_FULL)) | LR_U_TOUCHED);
        l->value = 0.0f;              /* the hand is heard */
        append(p, l, e, 0, e->hcap);
    } else if (l->ui & LR_U_FULL)
        return;
    if (same(h, e->hcap))
        return;
    e->hcap = h;
    append(p, l, e, pos, h);
}

/* the take's position of lane l now; 0: not playing. Moves the anchor; a new pass (or a wrap) clears a manual mute */
static int play(const struct lr_pool *p, struct lr_lane *l, struct lle *e, int64_t now, float hand, float *h)
{
    uint32_t L = l->len, T = L * l->loops;
    if (!L || l->loops - 1u > 1u || !l->count)
        return 0;
    int64_t d = now - e->anchor;
    int wrap = 0;
    if (d < 0 || d >= (int64_t)T) {
        if (d >= (int64_t)T && d < 2 * (int64_t)T)
            e->anchor += T;
        else
            e->anchor = now - (int64_t)mod_s64(now - (int64_t)l->start, T);
        d = now - e->anchor;
        e->cur = 0;
        wrap = 1;
    }
    uint32_t pos = (uint32_t)d;
    uint8_t k = (uint8_t)(pos >= L);
    if (k != e->lastk || wrap || !(e->fl & FL_HREF)) {   /* a pass start: the take plays against the hand now */
        e->lastk = k;
        e->href = hand;
        e->fl |= FL_HREF;
        l->ui &= (uint8_t)~LR_U_MUTED;
    }
    if (!same(hand, e->href))
        l->ui |= LR_U_MUTED;          /* manual: the hand wins until the next pass start */
    if (l->ui & LR_U_MUTED)
        return 0;
    const struct lr_ev *ev = lr_buf((struct lr_pool *)p, l->buf);
    unsigned c = e->cur, n = l->count;
    if (c >= n || ev[c].pos > pos)
        c = 0;
    while (c + 1u < n && ev[c + 1u].pos <= pos)
        c++;
    e->cur = (uint16_t)c;
    *h = ev[c].h;
    return 1;
}

/* one parameter object's hand entries: `zero` in (on) or their own back (off) */
static void swap_par(uint8_t *par, unsigned set, const uint8_t *const *orig, int on)
{
    for (unsigned j = 0; j < 4u; j++)
        if (set >> j & 1u) {
            const uint8_t **src = (const uint8_t **)(par + 8u * j);
            if (on ? *src == orig[j] : *src == (const uint8_t *)zero)
                *src = on ? (const uint8_t *)zero : orig[j];
        }
}

/* a pad lane's mode: the hand out of its parameter's sum (on: the take plays) or in (off: the knob alone) */
static void pad_mode(struct lr_lane *l, struct lle *e, int on)
{
    unsigned set = e->swp;
    if (on) {
        if (set)
            return;
        unsigned want = 1u | (unsigned)(l->ccmask & ~(1u << e->sslot) & 7u) << 1;
        for (unsigned y = 0; y < (e->kind == K_B ? 2u : 1u); y++)
            for (unsigned j = 0; j < 4u; j++) {
                const uint8_t *src = *(const uint8_t *const *)(e->u.p.par[y] + 8u * j);
                if ((want >> j & 1u) && src && src != (const uint8_t *)zero) {
                    e->u.p.orig[y][j] = src;
                    if (!y)
                        set |= 1u << j;
                }
            }
        if (!set)
            return;
    } else if (!set)
        return;
    swap_par(e->u.p.par[0], set, e->u.p.orig[0], on);
    if (e->kind == K_B)
        swap_par(e->u.p.par[1], set, e->u.p.orig[1], on);
    else {                            /* the voices sounding now hold copies of the parameter */
        uint8_t *pool = *(uint8_t **)(e->u.p.pad + PAD_VOICES);
        uint32_t id = *(const uint32_t *)(e->u.p.pad + PAD_ID);
        for (unsigned v = 0; pool && v < VOICES; v++) {
            uint8_t *vc = pool + v * VOICE_SIZE;
            if (*(const uint32_t *)(vc + 4) == id && vc[0x2c])
                swap_par(vc + e->voff, set, e->u.p.orig[0], on);
        }
    }
    e->swp = (uint8_t)(on ? set : 0u);
}

/* playing: the knob entry still on `zero`? (a stock write there is a manual change; a CC entry's source is only
   written by a slot setup, which takes the lane off first) */
static inline int pad_intact(const struct lle *e)
{
    return !(e->swp & 1u) || *(const uint8_t *const *)e->u.p.par[0] == (const uint8_t *)zero;
}

static void auto_stop(uint8_t *engine)
{
    if (!engine[E_REC] || !engine[E_PLAY] || engine[E_REC2])
        return;
    uint8_t held = engine[E_HELD];
    fw_rec_press(engine, 1);          /* stock's own REC press: recording off, its LED and messages as a real press */
    engine[E_HELD] = held;
}

/* armed: the longest playing loop's pass start; 1 = the take starts now (g->tstart, g->len, st->bind set) */
static int arm_wait(struct lr_state *st, struct lre *g, const uint8_t *engine)
{
    unsigned best = 0xffu;
    uint32_t bestL = 0;
    const uint8_t *bs = 0;
    if (!engine[E_PLAY])
        return 0;
    if ((RCC_AHB4ENR & BKPRAMEN) && CLK->magic == CLK_MAGIC)
        for (unsigned i = 0; i < 16u; i++) {
            uint8_t *seq = (uint8_t *)CLK->slot[i].seq;
            if (!seq || !seq_playing(seq))
                continue;
            uint32_t L = loop_len(seq);
            if (L > bestL) {
                best = i;
                bestL = L;
                bs = seq;
            }
        }
    int64_t now, base;
    uint32_t pat;
    if (best == 0xffu) {
        best = LR_BAR;
        bestL = LR_BAR_TICKS;
        now = *(const int64_t *)(engine + E_TICK);
        base = now - (int64_t)mod_s64(now, LR_BAR_TICKS);
        pat = 0;
    } else {
        now = CLK->slot[best].now;
        const uint8_t *pt = *(const uint8_t *const *)(bs + SEQ_PLAYING);
        base = *(const int64_t *)(pt + PAT_BASE);
        pat = (uint32_t)pt;
    }
    int start;
    if (best != g->cand)              /* a new candidate: only if its loop has just begun */
        start = now >= base && (uint64_t)(now - base) * 32u < bestL;
    else
        start = pat != g->cpat || (uint32_t)base != g->cbase;
    g->cand = (uint8_t)best;
    g->cpat = pat;
    g->cbase = (uint32_t)base;
    if (!start)
        return 0;
    g->tstart = base;
    g->len = bestL;
    st->bind = (uint8_t)best;
    return 1;
}

static void take_start(struct lr_state *st, struct lr_pool *p, uint32_t lanes)
{
    struct lre *g = lre_of(st);
    uint32_t pn = 0;
    g->touch = 0;
    st->pass = 0;
    for (uint32_t m = lanes; m; m &= m - 1u) {
        struct lr_lane *l = &p->lane[__builtin_ctz(m)];
        struct lle *e = lle_of(l);
        float h;
        if (lane_hand(l, e, e->fl & FL_MIX, &h, &pn))
            e->hcap = h;
        l->ui &= (uint8_t)~(LR_U_TOUCHED | LR_U_FULL);
    }
    phase_set(st, LR_P_REC);
}

/* ---- audio task: every block ---- */
static __attribute__((noinline)) void tick(const uint8_t *engine, uint8_t *j3);

/* seqsrc_tick, every block. `used` is cleared only by the audio task (a lane the GUI freed leaves it once it is off its
   parameter); with no lane in use this is all a block costs (a load request then needs no answer: lr_lane_load) */
void lr_tick(const uint8_t *engine, uint8_t *j3)
{
    if (*(const uint16_t *)(j3 + J3_FXS + 14))   /* LR_GATE */
        tick(engine, j3);
}

static void idle_check(struct lr_state *st)
{
    if (!st->used && st->load == LR_L_IDLE) {   /* the last lane gone: the next one starts from the flags as they are */
        lre_of(st)->seeded = 0;
        if (st->phase)
            phase_set(st, LR_P_IDLE);
        LR_GATE((uint8_t *)st - J3_LREC) = 0;
    }
}

static __attribute__((noinline)) void tick(const uint8_t *engine, uint8_t *j3)
{
    struct lr_state *st = (struct lr_state *)(j3 + J3_LREC);
    struct lre *g = lre_of(st);
    struct lr_pool *p = pool_ok(st);
    if (!p) {
        st->used = 0;
        st->load = st->load == LR_L_REQ ? LR_L_ACK : st->load;
        idle_check(st);
        return;
    }
    g->engine = engine;
    if (st->load == LR_L_REQ) {        /* a project load next: cancel the take, every lane off and free */
        if (st->phase)
            cancel(st, p);
        for (unsigned k = 0; k < LR_LANES; k++) {
            if (g->att >> k & 1u)
                attach(g, k, &p->lane[k], lle_of(&p->lane[k]), 0);
            if (p->lane[k].bound != LR_FREE)
                lane_free(&p->lane[k]);
        }
        st->used = 0;
        DMB();
        st->load = LR_L_ACK;
    }
    if (st->load != LR_L_IDLE) {
        idle_check(st);
        return;
    }
    /* REC */
    unsigned fl = (engine[E_REC] ? F_REC : 0u) | (engine[E_HELD] ? F_HELD : 0u) |
                  (engine[E_PLAY] ? F_PLAY : 0u) | (engine[E_REC2] ? F_REC2 : 0u);
    unsigned pv = g->prev;
    g->prev = (uint8_t)fl;
    if (!g->seeded) {
        g->seeded = 1;
        g->cand = 0xff;
        if (st->phase)
            cancel(st, p);
        pv = fl;
    }
    unsigned ph = st->phase;
    int again = ((fl ^ pv) & F_REC) && (fl & pv & F_PLAY);   /* REC pressed while playing */
    int held_up = (fl & ~pv & F_HELD) && !(fl & F_PLAY);   /* REC pressed while stopped */
    if (ph == LR_P_IDLE) {
        if (!(fl & F_REC2) && st->used && (((fl & ~pv & F_REC) && (fl & F_PLAY)) || held_up)) {
            g->cand = 0xff;
            phase_set(st, LR_P_ARMED);
            ph = LR_P_ARMED;
        }
    } else if (ph == LR_P_ARMED) {
        if (held_up || (again && (fl & F_REC) == 0) || (fl & F_REC2)) {
            phase_set(st, LR_P_IDLE);
            ph = LR_P_IDLE;
        }
    } else if (again || (fl & ~pv & F_REC2)) {
        if (ph == LR_P_REC)
            phase_set(st, LR_P_ENDING);
        ph = LR_P_ENDING;
    }
    if (ph == LR_P_ARMED && arm_wait(st, g, engine)) {
        take_start(st, p, st->used);
        ph = LR_P_REC;
    }
    int64_t tnow = 0;
    uint32_t tpos = 0;
    if (ph >= LR_P_REC) {
        if (!clk_now(st->bind, engine, &tnow)) {
            commit(st, p, st->pass + 1u);     /* STOP: the passes begun */
            ph = LR_P_IDLE;
        } else {
            int64_t d = tnow - g->tstart;
            if (d < 0)
                d = 0;
            while (d >= (int64_t)g->len * (st->pass + 1u)) {
                st->pass++;
                if (ph == LR_P_ENDING || st->pass >= 2u) {
                    unsigned n = st->pass > 2u ? 2u : st->pass;
                    commit(st, p, n);
                    if (n == 2u && ph == LR_P_REC)
                        auto_stop((uint8_t *)engine);
                    ph = LR_P_IDLE;
                    break;
                }
            }
            if (ph >= LR_P_REC) {
                tpos = (uint32_t)d;
                st->progress = (uint16_t)((float)tpos * (65535.0f / 2.0f) / (float)g->len);
            }
        }
    }
    /* the lanes (a clock read once for the lanes that follow it) */
    int64_t cnow = 0;
    unsigned cb = 0xffu, cok = 0;
    for (uint32_t m = st->used; m; m &= m - 1u) {
        unsigned k = (unsigned)__builtin_ctz(m), att = g->att >> k & 1u;
        struct lr_lane *l = &p->lane[k];
        struct lle *e = lle_of(l);
        unsigned mixed = e->fl & FL_MIX;   /* a send's mix of the block before (it sets it again) */
        if (mixed)
            e->fl &= (uint8_t)~FL_MIX;
        if (l->req) {
            __atomic_fetch_and(&l->req, (uint8_t)~LR_R_CLEAR, __ATOMIC_SEQ_CST);
            l->take = LR_EMPTY;
            l->count = 0;
            if (e->kind == K_A || e->kind == K_B)
                pad_mode(l, e, 0);
            l->value = 0.0f;
            l->ui &= (uint8_t)~(LR_U_PLAYING | LR_U_MUTED);
            l->serial++;
        }
        if (l->bound != LR_BOUND) {
            if (l->bound == LR_FREE) { /* freed by the GUI: off its parameter, out of `used` */
                if (att)
                    attach(g, k, l, e, 0);
                l->ui = 0;
                l->value = 0.0f;
                __atomic_fetch_and(&st->used, ~(1u << k), __ATOMIC_SEQ_CST);
            }
            continue;
        }
        if (ph < LR_P_REC && l->take != LR_TAKE && !att)
            continue;                 /* an empty lane, no take recording: nothing to do */
        int pad = (e->kind == K_A || e->kind == K_B) && e->sowner == l->owner && e->starget == l->target &&
                  e->sslot == l->slot;
        int want = pad && l->take == LR_TAKE;
        if (want != (int)att)
            attach(g, k, l, e, want);
        float h, hand = 0.0f;
        int have = 0;
        if (ph >= LR_P_REC && (pad || is_send(l->target))) {
            uint32_t snow = 0;
            int got = lane_hand(l, e, mixed, &h, &snow);
            if (got) {
                uint32_t pos = tpos, sd = snow - (uint32_t)g->tstart;
                if (got == 2 && sd < 2u * g->len)
                    pos = sd;         /* a send: the position its mix had */
                capture(st, p, k, l, e, h, pos);
                hand = h;
                have = pad;
            }
        }
        if (!pad || l->take != LR_TAKE || (l->ui & LR_U_TOUCHED)) {
            if (pad) {
                pad_mode(l, e, 0);    /* recording it now (the hand is heard) */
                l->value = 0.0f;
            }
            if (pad || !is_send(l->target))
                l->ui &= (uint8_t)~LR_U_PLAYING;
            continue;                 /* the sends play in their mix (lr_send) */
        }
        if (e->swp && !pad_intact(e)) {   /* stock wrote a hand entry: manual */
            pad_mode(l, e, 0);
            l->ui |= LR_U_MUTED;
            have = 0;
        }
        if (l->bind != cb) {
            cb = l->bind;
            cok = (unsigned)clk_now(cb, engine, &cnow);
        }
        if (!have)
            hand = lane_hand0(l, e);
        if (cok && play(p, l, e, cnow, hand, &h)) {
            pad_mode(l, e, 1);        /* the hand out of the sum, the take's value in */
            l->value = h;
            l->ui |= LR_U_PLAYING;
        } else {
            pad_mode(l, e, 0);        /* the knob alone */
            l->value = 0.0f;
            l->ui &= (uint8_t)~LR_U_PLAYING;
        }
    }
    idle_check(st);
}

/* ---- the sends (fxsend.c, audio task, in stock's send mixes): lane ln on send sb (fxsend.c's s[] index) at stock's
   gain g; the gain to mix at (0: not mixed) ---- */
float lr_send(const uint8_t *j3, unsigned ln, unsigned sb, float g)
{
    struct lr_state *st = (struct lr_state *)(j3 + J3_LREC);
    struct lr_pool *p = pool_ok(st);
    if (!p || ln >= LR_LANES || st->load != LR_L_IDLE)
        return g;
    struct lr_lane *l = &p->lane[ln];
    unsigned b = sb & 31u, target = (sb > 31u ? P_FX3 : P_FX1) + (b & 1u);
    if (l->bound != LR_BOUND || l->owner != LR_OWN_PAD(b >> 1) || l->target != target)
        return g;
    struct lle *e = lle_of(l);
    struct lre *q = lre_of(st);
    int64_t now;
    e->kind = K_SEND;
    e->sb = (uint8_t)sb;
    e->u.s.sh = g;
    e->fl |= FL_MIX;
    if (st->phase >= LR_P_REC && clk_now(st->bind, q->engine, &now))
        e->u.s.snow = (uint32_t)now;
    else
        e->u.s.snow = (uint32_t)q->tstart + 0x80000000u;   /* outside the take: never a position in it */
    float h;
    if (l->take != LR_TAKE || (l->ui & LR_U_TOUCHED) || !clk_now(l->bind, q->engine, &now) || !play(p, l, e, now, g, &h)) {
        l->ui &= (uint8_t)~LR_U_PLAYING;
        return g;
    }
    l->value = h;
    l->ui |= LR_U_PLAYING;
    return h;
}

/* ---- the slot setups (audio task) ---- */
static const struct {
    uint16_t target, param;           /* the voice's parameter (envmod.c's table); the pad's own copy is at + 4 */
} targets[] = {
    {2, 0x150}, {4, 0x150}, {9, 0x47c}, {10, 0x4b0}, {11, 0x448}, {0x11, 0x334}, {0x3c, 0x388}, {0x3e, 0x3bc},
    {0x40, 0x3f0}, {0x5c, 0x288}, {0x5d, 0x2bc}, {0x62, 0x184}, {0x8f, 0x1b8}, {0x90, 0x1ec}, {0x91, 0x220},
    {0x92, 0x254}, {200, 0x2f8},
};
static const struct {
    uint16_t target, param;           /* the first layer's parameter (envmod.c's table) */
} targets_b[] = {
    {2, 0x2b8}, {4, 0x2b8}, {0x11, 0x484}, {0x3c, 0x514}, {0x3e, 0x548}, {0x40, 0x57c}, {0x5c, 0x2f4}, {0x62, 0x26c},
    {200, 0x448},
};

static uint16_t pad_owner(const uint8_t *pad)
{
    uint32_t id = *(const uint32_t *)(pad + PAD_ID);
    return (uint16_t)LR_OWN_PAD(((id >> 8) & 3u) * 4u + (id & 3u));
}

/* The block a setup lands in (2.6). The slot setups run in the control tick, after lr_tick and before the block is
   rendered (FUN_08053164's message part, then the mix): a take the setup takes off its parameter would leave that one
   block to the hand. It plays again at once, as the next tick would play it: the value this block's tick chose (the
   event at the play cursor, which only the tick moves), the hand out of the sum again with the sources the setup left.
   Only a take that was playing (LR_U_PLAYING: not muted); for another slot's setup only while the hand is still the
   one the take plays against (else the next tick mutes it: a manual change, which the setup block hears as well). */
static void resume(struct lr_pool *p, struct lr_lane *l, struct lle *e, int hand)
{
    e->fl &= (uint8_t)~FL_RESUME;
    if (l->bound != LR_BOUND || l->take != LR_TAKE || !(l->ui & LR_U_PLAYING) || (e->kind != K_A && e->kind != K_B) ||
        e->cur >= l->count || (hand && !same(lane_hand0(l, e), e->href)))
        return;
    pad_mode(l, e, 1);
    l->value = lr_buf(p, l->buf)[e->cur].h;
}

void lr_setup_end(void)
{
    struct lr_state *st = lr_state();
    struct lr_pool *p = st ? pool_ok(st) : 0;
    if (!p || !st->resume)
        return;
    st->resume = 0;
    for (unsigned k = 0; k < LR_LANES; k++)
        if (lle_of(&p->lane[k])->fl & FL_RESUME)
            resume(p, &p->lane[k], lle_of(&p->lane[k]), 1);
}

int lr_setup_pad(uint8_t *pad, uint8_t *cmd, int class_b)
{
    uint16_t *source = (uint16_t *)(cmd + 0x14), code = *source;
    unsigned target = *(const uint32_t *)(cmd + 0xc) & 0xffffu;
    unsigned slot = *(const uint32_t *)(cmd + 0x10) & (class_b ? 0xffffu : 0xffu);
    struct lr_state *st = lr_state();
    struct lr_pool *p = st ? pool_ok(st) : 0;
    struct lre *g = st ? lre_of(st) : 0;
    uint16_t owner = pad_owner(pad);
    unsigned own = LR_LANES;          /* the slot's own lane, if its take was playing */
    if (p)                            /* the slot's lane, if one had it: off the parameter (stock's or ours follows) */
        for (unsigned k = 0; k < LR_LANES; k++) {
            struct lle *e = lle_of(&p->lane[k]);
            if ((e->kind != K_A && e->kind != K_B) || e->sowner != owner || e->starget != target || e->u.p.pad != pad)
                continue;
            if (e->sslot == slot) {
                if (g->att >> k & 1u) {
                    if (e->swp)
                        own = k;
                    attach(g, k, &p->lane[k], e, 0);
                }
                e->kind = K_NONE;
            } else if (e->swp) {          /* another slot of a playing take's parameter: its entries back first, then
                                             (lr_setup_end) out again with what the setup put there */
                pad_mode(&p->lane[k], e, 0);
                p->lane[k].value = 0.0f;
                e->fl |= FL_RESUME;
                st->resume = 1;
            }
        }
    if (!LR_IS_SRC(code))
        return 0;
    uint8_t *par0 = 0, *par1 = 0;
    unsigned voff = 0;
    if (!class_b) {
        *source = SRC_VELOCITY;        /* stock replaces the slot's entry ... */
        fw_setup(pad, cmd);
        *source = code;
        uint8_t *e = pad + PAD_LIST;   /* ... which then says LREC: stock's voice attach skips it */
        uint32_t n = *(const uint32_t *)(pad + PAD_COUNT);
        for (uint32_t i = 0; i < n && i < 8; i++, e += 12)
            if (*(uint16_t *)(e + 4) == target && e[8] == slot && *(uint16_t *)(e + 6) == SRC_VELOCITY)
                *(uint16_t *)(e + 6) = code;
        for (unsigned k = 0; k < sizeof targets / sizeof *targets; k++)
            if (targets[k].target == target) {
                voff = targets[k].param;
                par0 = pad + voff + 4;
                break;
            }
    } else {
        for (unsigned k = 0; k < sizeof targets_b / sizeof *targets_b; k++)
            if (targets_b[k].target == target) {
                par0 = pad + targets_b[k].param;
                par1 = par0 + LAYER_STEP;
                break;
            }
        if (!par0) {                   /* a target with no table entry: as "none" */
            *source = 0;
            fw_setup_b(pad, cmd);
            *source = code;
        }
    }
    if (!par0 || slot > 2u)
        return 1;
    fw_attach(0.0f, par0, 0, (int)slot);  /* no source until a take is committed */
    if (par1)
        fw_attach(0.0f, par1, 0, (int)slot);
    struct lr_lane *l = lr_lane_of(code);
    if (!l)
        return 1;
    if (l->bound == LR_BOUND && (l->owner != owner || l->target != target || l->slot != slot))
        return 1;                      /* the lane is another slot's (a pasted pad's copy of the code): this slot plays
                                          nothing, as lr_send does for a send; the owner's take plays on */
    unsigned k = l->tag & 0xfu;
    struct lle *e = lle_of(l);
    if (g->att >> k & 1u)              /* still on another slot's parameter */
        attach(g, k, l, e, 0);
    e->kind = K_NONE;
    DMB();
    e->u.p.pad = pad;
    e->u.p.par[0] = par0;
    e->u.p.par[1] = par1;
    e->u.p.amt = (float)*(const int16_t *)(cmd + 0x16) * 0.001f;
    e->voff = (uint16_t)voff;
    e->sowner = owner;
    e->starget = (uint16_t)target;
    e->sslot = (uint8_t)slot;
    e->fl &= (uint8_t)~FL_HREF;
    e->swp = 0;
    e->kind = (uint8_t)(class_b ? K_B : K_A);
    if (l->bound == LR_BOUND && l->take == LR_TAKE && l->owner == owner && l->target == target && l->slot == slot) {
        attach(g, k, l, e, 1);
        if (k == own)
            resume(p, l, e, 0);        /* its own setup (an Amount turn): the take plays on in this block */
    }
    return 1;
}

int lr_setup_fx(uint8_t *engine, uint8_t *cmd)
{
    uint16_t *source = (uint16_t *)(cmd + 0x14), code = *source;
    if (!LR_IS_SRC(code))
        return 0;
    *source = 0;                       /* LREC on the delay / reverb (not offered, LR_FX_CELLS 0): as "none" */
    fw_fx_setup(engine, cmd);
    *source = code;
    return 1;
}

/* ---- GUI task ---- */
struct mslot {
    int32_t amount;
    uint16_t src, dest;
    int16_t slot;
    uint16_t _r;
};

static const struct mslot *cell_slots(unsigned p, unsigned *n)
{
    const uint8_t *cell = (const uint8_t *)APP_PADS + (p >> 2) * 0xf0u + (p & 3u) * 0x30u;
    const struct mslot *e = *(const struct mslot *const *)(cell + CELL_MODS);
    *n = e ? *(const uint16_t *)(cell + CELL_MODS + 4) : 0u;
    if (*n > 32u)
        *n = 0;
    return e;
}

static uint8_t cc_mask(const struct mslot *e, unsigned n, unsigned dest)
{
    unsigned m = 0;
    for (unsigned i = 0; i < n; i++)
        if (e[i].dest == dest && (e[i].src & 0x8000u) && (unsigned)e[i].slot < 3u)
            m |= 1u << e[i].slot;
    return (uint8_t)m;
}

static void gui_free(struct lr_state *st, unsigned k, struct lr_lane *l)
{
    (void)st, (void)k;
    l->bound = LR_FREE;               /* the audio task takes it off its parameter and out of `used` */
    DMB();
    l->gen = (uint8_t)((l->gen + 1u) & 0x7fu);   /* the code's 7 bits (LR_GEN) */
}

/* a destination already has a bound lane (other than lane `self`) */
static int taken(const struct lr_pool *p, unsigned owner, unsigned target, unsigned self)
{
    for (unsigned k = 0; k < LR_LANES; k++)
        if (k != self && p->lane[k].bound == LR_BOUND && p->lane[k].owner == owner && p->lane[k].target == target)
            return 1;
    return 0;
}

static void claim(struct lr_state *st, struct lr_pool *p)
{
    for (unsigned c = 0; c < 16u; c++) {
        unsigned n;
        const struct mslot *e = cell_slots(c, &n);
        for (unsigned i = 0; i < n; i++) {
            unsigned src = e[i].src;
            if (!LR_IS_SRC(src) || LR_LANE(src) >= LR_LANES || (unsigned)e[i].slot > 2u)
                continue;
            struct lr_lane *l = &p->lane[LR_LANE(src)];
            if (l->bound != LR_LOADED || l->gen != LR_GEN(src) || taken(p, LR_OWN_PAD(c), e[i].dest, LR_LANE(src)))
                continue;
            l->owner = (uint16_t)LR_OWN_PAD(c);
            l->target = e[i].dest;
            l->slot = (uint8_t)e[i].slot;
            l->ccmask = cc_mask(e, n, e[i].dest);
            DMB();
            l->bound = LR_BOUND;
        }
    }
    for (unsigned k = 0; k < LR_LANES; k++)
        if (p->lane[k].bound == LR_LOADED)
            gui_free(st, k, &p->lane[k]);
}

/* stock's slot write path (FUN_0809a5ac, message 0x71's: the app's set message, as seqpage.c posts it): the cell's slot
   record written back as it is, the engine told (FUN_0804c6d4: the pad's slot setup -> lr_setup_pad), the page
   refreshed, the project marked changed. id 0 is no row stock writes (its rows are 0x52..0x55) */
struct lr_setmsg {
    uint16_t id, _r0;
    uint32_t tag;
    uint16_t pad, _r1;
    int32_t c, d, e;
};
#define fw_slot_set   ((void (*)(uint8_t *app, const struct lr_setmsg *m))FN(0x0809a5ac))
#define APP           ((uint8_t *)0x24020088u)

static void slot_tell(unsigned c, unsigned target, unsigned slot)
{
    struct lr_setmsg m = {0x71, 0, 0, (uint16_t)((c >> 2) << 4 | (c & 3u)), 0, (int32_t)(target << 16 | slot), 0, 0};
    fw_slot_set(APP, &m);
}

/* lane l's identity moved to cell c's slot (target, slot): the audio task takes it off the old slot's parameter (its
   setup no longer matches), the slot's setup sent again binds it there */
static void rebind(struct lr_lane *l, unsigned c, const struct mslot *e, unsigned n, unsigned target, unsigned slot)
{
    l->bound = LR_LOADED;             /* the audio task leaves it alone while its identity changes */
    DMB();
    l->owner = (uint16_t)LR_OWN_PAD(c);
    l->target = (uint16_t)target;
    l->slot = (uint8_t)slot;
    l->ccmask = cc_mask(e, n, target);
    DMB();
    l->bound = LR_BOUND;
}

/* A pasted pad (stock's COPY / PASTE copies the slot records) holds the original's LREC code: the copy gets a lane of its
   own with the same take, field by field (lr_clone), and its slot the new code; the original keeps its lane. 1 = done */
static int lr_clone(struct lr_state *st, struct lr_pool *p, struct lr_lane *l, unsigned c, struct mslot *ms,
                    const struct mslot *e, unsigned n)
{
    uint32_t busy = lre_of(st)->att | lre_of(st)->touch | st->used;
    unsigned k2 = 0;
    while (k2 < LR_LANES && (p->lane[k2].bound != LR_FREE || (busy >> k2 & 1u)))
        k2++;
    if (k2 >= LR_LANES)
        return 0;                     /* no lane: the copy stays linked (the frame upkeep moves the lane to it if the
                                         original lets it go) */
    struct lr_lane *d = &p->lane[k2];
    uint32_t s = l->serial;
    DMB();
    unsigned take = l->take, cnt = l->count, buf = l->buf;
    uint8_t loops = l->loops, bind = l->bind;
    uint32_t len = l->len, start = l->start;
    if (take == LR_TAKE && (!cnt || cnt > LR_CAP || buf >= LR_BUFS))
        return 0;
    if (take != LR_TAKE)
        cnt = 0;
    const struct lr_ev *from = lr_buf(p, buf);
    struct lr_ev *to = lr_buf(p, d->buf);
    for (unsigned i = 0; i < cnt; i++) {
        to[i].pos = from[i].pos;
        to[i].h = from[i].h;
    }
    DMB();
    if (l->serial != s)
        return 0;                     /* committed, cleared or loaded meanwhile: the next visit */
    d->take = LR_EMPTY;
    d->ui = 0;
    d->req = 0;
    d->value = 0.0f;
    d->loops = loops;
    d->bind = bind;
    d->len = len;
    d->start = start;
    d->count = (uint16_t)cnt;
    d->owner = (uint16_t)LR_OWN_PAD(c);
    d->target = ms->dest;
    d->slot = (uint8_t)ms->slot;
    d->ccmask = cc_mask(e, n, ms->dest);
    lle_fresh(lle_of(d));
    DMB();
    d->take = (uint8_t)(cnt ? LR_TAKE : LR_EMPTY);
    d->serial++;
    DMB();
    d->bound = LR_BOUND;
    __atomic_fetch_or(&st->used, 1u << k2, __ATOMIC_SEQ_CST);
    LR_GATE((uint8_t *)st - J3_LREC) = 1;
    ms->src = (uint16_t)LR_CODE(k2, d->gen);
    slot_tell(c, ms->dest, (unsigned)ms->slot);
    return 1;
}

/* lane k's slot still holds its code (a lane that is not a pad's: yes) */
static int holds(const struct lr_lane *l, unsigned k)
{
    unsigned n;
    if ((l->owner & ~0xfu) != LR_OWN_PAD(0))
        return 1;
    const struct mslot *e = cell_slots(l->owner & 0xfu, &n);
    for (unsigned i = 0; i < n; i++)
        if (e[i].dest == l->target && (unsigned)e[i].slot == l->slot)
            return e[i].src == LR_CODE(k, l->gen);
    return 0;
}

/* cells c .. end - 1: a slot naming another slot's lane is a pasted copy. It gets a lane of its own with the take as it
   is now; if the original's slot let go of the lane first, the lane itself goes over to it, take and all */
static inline __attribute__((always_inline)) void copies(struct lr_state *st, struct lr_pool *p, unsigned c,
                                                         unsigned end)
{
    for (; c < end; c++) {
        unsigned n;
        struct mslot *e = (struct mslot *)cell_slots(c, &n);
        for (unsigned i = 0; i < n; i++) {
            unsigned src = e[i].src, k = LR_LANE(src);
            if (!LR_IS_SRC(src) || k >= LR_LANES || (unsigned)e[i].slot > 2u)
                continue;
            struct lr_lane *l = &p->lane[k];
            if (l->bound != LR_BOUND || l->gen != LR_GEN(src) ||
                (l->owner == LR_OWN_PAD(c) && l->target == e[i].dest && l->slot == (unsigned)e[i].slot) ||
                taken(p, LR_OWN_PAD(c), e[i].dest, LR_LANES))
                continue;
            if (holds(l, k))
                lr_clone(st, p, l, c, &e[i], e, n);
            else {
                rebind(l, c, e, n, e[i].dest, (unsigned)e[i].slot);
                slot_tell(c, e[i].dest, (unsigned)e[i].slot);
            }
        }
    }
}

static __attribute__((noinline)) void copies_all(struct lr_state *st, struct lr_pool *p)
{
    copies(st, p, 0, 16);
}

/* A copy waiting for its lane shares the original's take. 2.6: it must not see that take change first. A take changes
   only by a commit (the audio task, while a take is armed, recording or ending: st->phase not idle), a Clear (lr_clear
   looks at every cell first), a load (every lane freed) or the slot changed (the lane goes over to the copy): so while
   a take is armed or recording, or the take state has just changed (st->serial), every cell is looked at every frame
   (the copy has its own lane from the first frame after the PASTE); otherwise one cell a frame, as 2.5 did */
void lr_frame(void)
{
    struct lr_state *st = lr_state();
    struct lr_pool *p = st ? pool_ok(st) : 0;
    if (!p || (!st->used && p->_r[0] == st->loads) || st->load != LR_L_IDLE)
        return;
    if (p->_r[0] != st->loads) {
        p->_r[0] = st->loads;
        claim(st, p);
    }
    unsigned c = p->_r[2]++ & 15u;
    if (p->_r[3] != st->serial) {     /* the take state changed since the last idle frame (_r[3]: its serial then) */
        if (st->phase == LR_P_IDLE)
            p->_r[3] = st->serial;
        copies_all(st, p);
    } else
        copies(st, p, c, c + 1);
    unsigned k = p->_r[1]++ & (LR_LANES - 1u);   /* one lane a frame: still its slot's? its CC slots */
    struct lr_lane *l = &p->lane[k];
    if (l->bound != LR_BOUND || (l->owner & ~0xfu) != LR_OWN_PAD(0))
        return;
    unsigned n;
    const struct mslot *e = cell_slots(l->owner & 0xfu, &n);
    for (unsigned i = 0; i < n; i++)
        if (e[i].dest == l->target && (unsigned)e[i].slot == l->slot) {
            if (e[i].src == LR_CODE(k, l->gen)) {
                l->ccmask = cc_mask(e, n, l->target);
                return;
            }
            break;
        }
    /* its slot holds something else now: a copy of the code elsewhere (a pasted pad not given a lane of its own yet)
       takes the lane over, take and all; else it goes */
    for (unsigned cc = 0; cc < 16u; cc++) {
        const struct mslot *f = cell_slots(cc, &n);
        for (unsigned i = 0; i < n; i++)
            if (f[i].src == LR_CODE(k, l->gen) && (unsigned)f[i].slot <= 2u && !taken(p, LR_OWN_PAD(cc), f[i].dest, k)) {
                rebind(l, cc, f, n, f[i].dest, (unsigned)f[i].slot);
                slot_tell(cc, f[i].dest, (unsigned)f[i].slot);
                return;
            }
    }
    gui_free(st, k, l);
}

uint32_t lr_pick(uint32_t owner, unsigned target, unsigned slot)
{
    struct lr_state *st = lr_state();
    if (!st || st->load != LR_L_IDLE || slot > 2u)
        return LR_CODE_NOLANE;
    struct lr_pool *p = lr_pool(1);
    if (!p)
        return LR_CODE_NOLANE;
    for (unsigned k = 0; k < LR_LANES; k++) {
        struct lr_lane *l = &p->lane[k];
        if (l->bound == LR_BOUND && l->owner == owner && l->target == target)
            return l->slot == slot ? LR_CODE(k, l->gen) : LR_CODE_NOLANE;   /* one take a destination */
    }
    uint32_t busy = lre_of(st)->att | lre_of(st)->touch | st->used;
    for (unsigned k = 0; k < LR_LANES; k++) {
        struct lr_lane *l = &p->lane[k];
        if (l->bound != LR_FREE || (busy >> k & 1u))
            continue;
        l->take = LR_EMPTY;
        l->count = 0;
        l->ui = 0;
        l->req = 0;
        l->value = 0.0f;
        l->owner = (uint16_t)owner;
        l->target = (uint16_t)target;
        l->slot = (uint8_t)slot;
        lle_fresh(lle_of(l));         /* no engine side until the slot's setup binds it (lr_setup_pad) */
        unsigned n = 0;
        const struct mslot *e = (owner & ~0xfu) == LR_OWN_PAD(0) ? cell_slots(owner & 0xfu, &n) : 0;
        l->ccmask = e ? cc_mask(e, n, target) : 0;
        l->serial++;
        DMB();
        l->bound = LR_BOUND;
        __atomic_fetch_or(&st->used, 1u << k, __ATOMIC_SEQ_CST);
        LR_GATE((uint8_t *)st - J3_LREC) = 1;     /* after `used` (the audio task clears it only with `used` 0) */
        return LR_CODE(k, l->gen);
    }
    return LR_CODE_NOLANE;
}

void lr_clear(uint32_t code)
{
    struct lr_lane *l = lr_lane_of(code);
    struct lr_state *st = lr_state();
    if (!l)
        return;
    if (st->load == LR_L_IDLE)
        copies_all(st, st->pool);     /* a copy not given its own lane yet keeps the take (lr_frame looks later) */
    __atomic_fetch_or(&l->req, (uint8_t)LR_R_CLEAR, __ATOMIC_SEQ_CST);
}

unsigned lr_ui_state(uint32_t code, uint32_t owner, unsigned target, unsigned slot)
{
    struct lr_lane *l = lr_lane_of(code);
    if (!l || l->owner != owner || l->target != target || l->slot != slot)
        return LR_UI_NOLANE;          /* no lane, or another slot's (a pasted pad's copy of the code, not yet its own) */
    struct lr_state *st = lr_state();
    if (l->ui & LR_U_TOUCHED)
        return LR_UI_REC;
    if (st->phase != LR_P_IDLE)
        return LR_UI_ARMED;
    if (l->take == LR_TAKE)
        return l->loops == 2 ? LR_UI_LOOP2 : LR_UI_LOOP1;
    return LR_UI_EMPTY;
}

/* ---- disk task ---- */
void lr_fileop(const uint8_t *mgr)
{
    struct lr_state *st = lr_state();
    if (!st)
        return;
    uint32_t rd = *(const volatile uint32_t *)(mgr + 0x120), wr = *(const volatile uint32_t *)(mgr + 0x124);
    unsigned cmd = rd != wr ? ((const volatile uint8_t *)mgr)[0x20u + (rd & 15u) * 16u + 4u] : 0u;
    if (cmd == 0x22) {
        if (st->load == LR_L_IDLE)
            st->load = LR_L_REQ;      /* the audio task cancels and frees before the load reads a take */
    } else if (st->load != LR_L_IDLE) {
        st->loads++;
        DMB();
        st->load = LR_L_IDLE;
    }
}

int lr_lane_load(void)
{
    struct lr_state *st = lr_state();
    if (!st)
        return -1;
    if (st->load == LR_L_REQ && !LR_GATE((uint8_t *)st - J3_LREC))
        st->load = LR_L_ACK;          /* no lane in use: nothing to cancel (the audio task does not tick) */
    uint32_t b0 = AUDIO_BLOCKS;
    for (uint32_t i = 0; st->load == LR_L_REQ && i < 1000000u; i++)
        if (AUDIO_BLOCKS - b0 > 8u)
            break;                    /* the audio task runs and has not answered: go on (it frees nothing late) */
    struct lr_pool *p = lr_pool(1);
    if (!p)
        return -1;
    uint32_t busy = lre_of(st)->att | lre_of(st)->touch | st->used;
    for (unsigned k = 0; k < LR_LANES; k++) {
        struct lr_lane *l = &p->lane[k];
        if (l->bound != LR_FREE || (busy >> k & 1u))
            continue;
        l->gen = (uint8_t)((l->gen + 1u) & 0x7fu);   /* the code's 7 bits (LR_GEN) */
        l->take = LR_EMPTY;
        l->count = 0;
        l->ui = 0;
        l->req = 0;
        l->value = 0.0f;
        lle_fresh(lle_of(l));         /* the take the decoder writes plays from its own start, not this lane's last */
        l->serial++;
        DMB();
        l->bound = LR_LOADED;
        __atomic_fetch_or(&st->used, 1u << k, __ATOMIC_SEQ_CST);
        LR_GATE((uint8_t *)st - J3_LREC) = 1;
        return (int)k;
    }
    return -1;
}
