/*
 * LIVE REC's take engine (liverec.h). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2: reached only from
 * bank 2 (seqsrc.c's tick and slot setups, fxsend.c's send mixes, wavetable_b2.c's frame and file hooks, seqpage.c and
 * liverec_ui.c / liverec_xml.c); without bank 2 an LREC slot does nothing.
 *
 * REC (audio task, lr_tick from seqsrc_tick, before the engine's control tick where the sequencer runs). Stock's
 * record flags on the engine (FUN_080524cc: + 0x38 playing, + 0x143 recording, + 0x144 the other record state, + 0x128d4
 * the REC button held). 2.7, free takes: playing, + 0x143 rising starts a take in that very block (its first block
 * tstart = the engine's sample clock >> 7, 375 blocks a second); stopped, the held flag rising arms one, which starts in
 * the block PLAY is first seen (REC again while stopped, or + 0x144, disarms). The take ends in the block where REC
 * toggles again while playing, + 0x144 rises, STOP is seen, or there is no room left for an event: its length T is the
 * blocks from its start to there, and every lane recorded in it plays at once from its start, looping over exactly T
 * (the end block plays position 0). The end press turned stock's note recording on (a take armed while stopped), or the
 * room ran out: stock's own REC press turns it off (FUN_080524cc, its one caller 0x0804cfc2 is this same audio task's
 * FUN_0804cb1c; the held byte is put back). A project load cancels a take. PLAY restarts every free take from its start
 * (lre.sync 0), or from where its sequence was when the take began (sync 1); stopped, the knob alone.
 *
 * CAPTURE. Every block of the take, each LREC lane's HAND: a pad parameter's knob entry plus its MIDI CC slots, summed
 * in stock's order (FUN_0806fb30: vfma over the active entries in index order), read from the pad's own copy of the
 * parameter; a send's gain as stock mixes it (fxsend.c), and while its pad is silent (stock mixes no send then) the
 * fader's own gain, the one that mix would use (send_hand; a fader at 0: 0). The first change against the
 * take's start touches the lane: it is recorded {pos, hand} at every change from there on (the lane is silent, the
 * hand heard); a lane never touched keeps its take. Commit: a touched lane's buffer swaps with its old one. Past LR_CAP
 * events a capture goes on in the arena's chunks (taken by the GUI or the disk task when the first take starts); with no
 * chunk left the old takes of the lanes touched in this take give theirs up first (they never play again), then the
 * take ends in that block. A lane with an old take and no spare buffer records in place (its old take gone). 2.7: a
 * pad's hand read in a block's tick is what the block before rendered (a knob turn, a CC or an LFO value lands in the
 * pad's event drain or render, after the tick), so it is recorded at the block before's position (the last block's at
 * the end press, takes_last): the replay lands in the block the hand did (a send's mix records its own block).
 * KNOB TAKES (2.7): Pitch, Start, Length, Loop Start and Loop End have no knob entry in their sum (the knob is an int of
 * the engine's pad): a take where that int moves first records the int (LR_LOOPS_KNOB, format 0x21); it plays as
 * stock's own knob message posted onto the engine's list of the block (knob_put), the CC slots on top staying live; the
 * lane sits on its slot at Amount 0, its value what the knob shows (knob_shown).
 * LEVEL WITH SATURATION ON (2.7): stock then plays the knob as the Saturation object's make-up gain, not in Level's sum: a
 * take records it there in the sum's own units, and plays by writing that object (level_hand, level_on).
 *
 * PLAYBACK. pos = (now - start) mod (loops x L) in the take's clock (a free take: blocks since its anchor, mod T); the
 * last event at or before pos is the recorded hand h. Pads: the lane is a source object (+ 4) on the LREC slot
 * (attached once a take is committed: before that the slot has no source, so a gated parameter stays off the
 * every-block path), its value v chosen so that the evaluator's sum of the hand entries and v gives h bit for bit
 * (Amount 100 %). Sends: the recorded gain replaces stock's (0: not mixed). A manual change of the hand (knob, touch,
 * CC) mutes the lane until the next pass start of its loop (a free take: its next start; for LR_GRACE blocks after its
 * commit or restart a change takes the reference again instead). 2.6 takes (loops 1 / 2, format 0x10) play exactly as
 * in 2.6, on their own clock; a free take's cursor moves by binary search when it has to go far (a pasted copy, a jump).
 *
 * CELL OBJECTS (2.7). Each cell has a class B and a class A engine object, both set up for every slot; + 0x29 marks
 * the one that sounds, and a lane binds only there (lr_setup_pad); lr_frame sends a slot's setup again if that byte ever
 * moved with none sent. Class A takes reach every voice of the pad, idle ones too (attach, pad_mode).
 *
 * MACROS (2.13, macro.h). The slots of the four are in the project's EQ record, looked at here as one cell more after
 * the 16 pads' (cell_of_owner). Such a lane is K_MAC and never on a parameter. Its hand is where the macro is sent
 * (struct mac to[]: the finger on the bar, the knob and a CC all end there), written between blocks by the GUI: what a
 * tick reads is this block's own, recorded at the take's position itself, and the take's last block needs nothing more
 * (takes_last). Playing, the value is the lane's own (lr_lane_value): macro.c's mac_tick, later in this very block, goes
 * there instead of to the hand. Everything else, REC to Clear, is a pad's.
 *
 * PICK (2.7). A slot picked LIVE REC holds LR_CODE_PEND* and its lane is only reserved (lr_soft: LR_SOFT, no mask but
 * lre.soft; the pool at the first); its setup binds the reserved lane's engine side, so the REC press makes it a bound
 * lane in the block the take starts (promote), and the GUI then writes the lane's code into the slot (convert). A pick
 * while a take is armed or recording joins it. Another Source picked lets the reservation go at once (lr_unsoft).
 *
 * COPIES (GUI task, lr_frame). Stock's pad PASTE copies the slot records, so the pasted pad's slot holds the original's
 * code. One cell a frame is looked at (every cell every frame while a take is armed or recording or the take state has
 * just changed, and every cell before a Clear: lr_frame): such a slot gets a lane of its own with the same take (copied
 * field by field, chunks too, checked against the original's serial), its slot the new code, and its setup is sent again
 * through stock's slot write (FUN_0809a5ac) so it plays at once; from then on a Clear, a new take or a change of either
 * slot leaves the other alone. With no free lane (or not enough free chunks) the copy stays on the original's (it plays
 * nothing and reads "No lane") and is tried again; if the original's slot lets go of it first, the lane goes over to the
 * copy, take and all.
 */
#include <stdint.h>
#include "liverec/liverec.h"
#include "padfx/padfx.h"
#include "macro/macro.h"

#define FN(addr) ((addr) | 1u)
typedef uint32_t u32a __attribute__((may_alias));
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
#define fw_lfo_rate   ((void (*)(uint8_t *lfo, const float *tempo, int one))FN(0x0806ef50))   /* a voice's / layer's
                                                                LFO: its rate from the Rate's sum (free or synced) */
#define fw_step_ticks ((steplen_fn)FN(0x0805cac0))    /* a sequence's step in ticks */
#define fw_eval       ((eval_fn)FN(0x0806fb30))       /* a parameter's sum */
#define fw_rec_press  ((recpress_fn)FN(0x080524cc))   /* stock's REC press */
#define fw_perm_alloc ((perm_alloc_fn)FN(0x0804436c))
#define fw_makeup     ((void (*)(uint8_t *sat, float db))FN(0x08070804))   /* a Saturation object's make-up gain */
#define fw_post       ((void (*)(const uint8_t *engine, const void *msg))FN(0x080518dc))   /* onto the engine's
                                                   message list of this block (FUN_0805f460 key 0x400 -> FUN_0804f504) */
#define fw_crit_in    ((void (*)(void))0x08087fd9u)   /* vPortEnterCritical */
#define fw_crit_out   ((void (*)(void))0x08088025u)   /* vPortExitCritical */

#define HEAP_TOP      (*(volatile uint32_t *)0x24000088u)
#define PERM_LOW      (*(volatile uint32_t *)0x2400008cu)
#define AUDIO_BLOCKS  (*(volatile uint32_t *)0x2400a58cu)
#define RCC_AHB4ENR   (*(volatile uint32_t *)0x580244e0u)
#define BKPRAMEN      (1u << 28)
#define DMB()         __asm__ volatile("dmb" ::: "memory")

/* the engine (FUN_08053164's r0, FUN_080524cc's r0: the same [r4 + 0xa74] in FUN_0804cb1c) */
#define E_TEMPO       0x18            /* float, BPM (0x0805b530, 0x08067e24: the engine is the pads' handlers' r1) */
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
#define SEQ_ID        0x18u           /* the engine's sequence id: 0x10000 | row << 8 | col */
#define SEQ_PLAYING   0xc20u          /* -> the playing pattern state */
#define PAT_BASE      0x38u           /* int64: this pass's loop start */
#define SEQ_STEPS     0x278u          /* the Step Count's parameter (its sum: + 512 x steps) */

/* pads */
#define PAD_ID        0x18
#define PAD_ACTIVE    0x29            /* 1 on the cell's sounding object: class B for cellmode 1 / 2 (0x08067a78,
                                         0x08067f42), class A otherwise (0x0805bac8, 0x0805ae4a); note start skips an
                                         object whose byte is 0 (A 0x08058554 / 0x0805b958, B 0x080682de / 0x08068608) */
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
    int64_t tstart;                   /* the take's first block (the engine's sample clock >> 7) */
    uint32_t soft;                    /* LR_SOFT lanes: the GUI sets a bit once it has filled the lane, the REC press
                                         takes them all (atomic exchange), the GUI clears one whose slot lets go */
    uint16_t mfrac;                   /* the take's sequence place when it began (struct lr_lane mbind / mfrac) */
    uint8_t mbind;
    uint8_t sync;                     /* 0: a free take restarts at PLAY at once (A); 1: when its sequence reaches where
                                         the take began (B) */
    uint8_t seeded, prev, rec0, promo;   /* prev: bit 0 + 0x143, 1 held, 2 playing, 3 + 0x144; rec0: + 0x143 when the
                                         take began; promo: lanes the press bound whose slots still hold LR_CODE_PEND* */
    const uint8_t *engine;            /* the engine, for the clocks in the send mixes */
    uint32_t secs;                    /* GUI: the length of the free take lr_ui_state last answered LR_UI_SECS for */
    uint8_t full;                     /* the tick: no room for an event this block (the take ends with it) */
    uint8_t gone;                     /* a lane let go of a pad stock reset (lost): the GUI looks at every lane */
    uint16_t lfo;                     /* lanes on an LFO Rate whose value moved: lfo_tell, at the end of the tick */
};
_Static_assert(sizeof(struct lre) <= sizeof(((struct lr_state *)0)->eng), "struct lre fits lr_state.eng");
#define F_REC 1u
#define F_HELD 2u
#define F_PLAY 4u
#define F_REC2 8u

enum { K_NONE, K_A, K_B, K_SEND, K_MAC };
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
            float kg;                 /* FX 3 / FX 4, while a take records: the fader's gain as the last tick read it */
        } s;
    } u;
    float href;                       /* the hand the take plays against (a change: manual) */
    float hcap;                       /* recording: the hand at the take's start, then the last captured */
    uint16_t cur;                     /* the playback cursor */
    uint16_t cbuf, ccount, cbytes;    /* recording: its buffer, events; cbytes: K1's low half on class B (kn1) */
    uint16_t voff;                    /* class A: the voice's parameter offset (class B: K1's high half) */
    uint16_t sowner, starget;         /* the identity the engine's setup saw */
    uint8_t sslot, kind, sb, fl;      /* sb: a send's index (K_SEND); a pad's: its knob int (kfields[], 0 none); fl: FL_* */
    uint8_t kfl, swp, tgen, lastk;    /* kfl: KF_* (a knob take, below); swp: the entries holding `zero` (bit j), in one
                                         halfword with kfl (the tick's quick test); lastk: the pass playing (0 / 1) */
    uint8_t a0, pend;                 /* a0: its slot's Amount was set from 0 by the LIVE REC pick, no take since (GUI
                                         sets, the commit clears); pend: bound by a press, its slot not given the code */
};
_Static_assert(sizeof(struct lle) <= sizeof(((struct lr_lane *)0)->eng), "struct lle fits lr_lane.eng");
#define FL_HREF 1u
#define FL_MIX 2u                     /* a send: its mix ran since the last tick */
#define FL_RESUME 4u                  /* a slot setup took the playing take off for stock's setup (lr_setup_end) */
#define FL_NOHC 8u                    /* recording: its hand not read yet (a lane bound after the take began) */
#define FL_WAITB 16u                  /* a free take waiting for its sequence's place (lre.sync 1; its anchor ANCHOR_NONE) */
#define FL_GRACE 32u                  /* a free take in its first LR_GRACE blocks after a commit or a restart (until its
                                         first wrap): a hand change takes the reference again instead of muting it */
#define KF_OWN 1u                     /* a knob take wrote its int into the field (K1: that int; the hand's own int is
                                         href's bits); a Level take writes the Saturation object (level_on) */
#define KF_TWIN 4u                    /* with KF_OWN: a slot setup gave this object the hand's int back; the next tick posts it
                                         for the cell's other object, which had the take's messages as well (knob_off) */
#define KF_CAP 2u                     /* recording: the knob moved first in this take: a knob take (K1: the last captured) */
#define LR_LEN_MAX (1u << 30)
#define ANCHOR_NONE ((int64_t)1 << 62)   /* lle.anchor of a take the engine has not played yet (a loaded or a copied
                                         one): no clock is that far, so play() anchors it from the take's own start */

/* a take written into a lane by the GUI or the disk task (lr_lane_load, a copy): the lane is free and in no mask, so
   the audio task does not look at its own fields; the take plays from its start, against the hand of its first block */
static void lle_fresh(struct lle *e)
{
    e->anchor = ANCHOR_NONE;
    e->cur = 0;
    e->lastk = 0;
    e->fl = FL_NOHC;                  /* (a pasted copy bound while a take records: its hand from there) */
    e->kind = K_NONE;
    e->kfl = 0;
    e->sb = 0;
    e->a0 = 0;
    e->pend = 0;
}

uint8_t *j3_block_b2(void);           /* padshape.c */

/* the tick's gate: a byte in fxsend.c's struct fxs (its spare + 14, within one load's reach of the J3 block; + 15 is
   padfx.h's), not 0 while any lane is in use (set after `used` by the GUI / disk task, cleared by the audio task once
   `used` is 0) */
#define LR_GATE(j3)   (*(volatile uint8_t *)((j3) + J3_FXS + 14))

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
    return l->bound - 1u < 2u && l->gen == LR_GEN(code) ? l : 0;   /* LR_LOADED or LR_BOUND (not a reservation) */
}

/* the lane reserved (LR_SOFT) or bound for slot (owner, target, slot), 0 none: what a slot holding LR_CODE_PEND* has.
   Only the lanes reserved or in use are looked at (the reservations read first: a press moving a lane from them into
   `used` between the two reads leaves it in one of them) */
static struct lr_lane *lane_by_id(const struct lr_state *st, struct lr_pool *p, unsigned owner, unsigned target,
                                  unsigned slot)
{
    uint32_t m = ((const struct lre *)(const void *)st->eng)->soft;
    DMB();
    uint32_t id = owner | target << 16;
    for (m |= st->used; m; m &= m - 1u) {
        struct lr_lane *l = &p->lane[__builtin_ctz(m)];
        if (*(const u32a *)(const void *)&l->owner == id && l->slot == slot && l->bound - (unsigned)LR_BOUND < 2u)
            return l;                 /* owner and target in one load (+ 12, + 14); LR_BOUND or LR_SOFT */
    }
    return 0;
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

static inline __attribute__((always_inline)) int seq_playing(const uint8_t *seq)
{
    return seq[0x58] && seq[0x30] && !seq[0x60];   /* FUN_0805d8c4's own test before it calls the player */
}

/* the sequence of cell i (0..15) if it is playing, 0 if not. The clock slots are in backup SRAM and outlive a restart:
   their pointer is followed only while what it points at says it is that cell's sequence (as euclid.c's play_step) */
static inline __attribute__((always_inline)) uint8_t *clk_seq(unsigned i)
{
    if (!(RCC_AHB4ENR & BKPRAMEN) || CLK->magic != CLK_MAGIC)
        return 0;
    uint8_t *seq = (uint8_t *)CLK->slot[i].seq;
    if (!seq || *(const uint32_t *)(seq + SEQ_ID) != (0x10000u | (i >> 2) << 8 | (i & 3u)) || !seq_playing(seq))
        return 0;
    return seq;
}

/* the audio block now: the engine's sample clock (u64 at + 0, 128 a block, running while stopped too) >> 7 */
static inline int64_t blk_of(const uint8_t *engine)
{
    return (int64_t)(*(const uint64_t *)engine >> 7);
}

/* clock `bind`'s now (the previous block's in the tick; LR_SECS: the block); 0: not playing */
static int clk_now(unsigned bind, const uint8_t *engine, int64_t *now)
{
    if (!engine || !engine[E_PLAY])
        return 0;                     /* transport stopped */
    if (bind == LR_BAR) {
        *now = *(const int64_t *)(engine + E_TICK);
        return 1;
    }
    if (bind == LR_SECS) {
        *now = blk_of(engine);
        return 1;
    }
    if (bind >= 16u || !clk_seq(bind))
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
    if (!(ccmask & 7u)) {             /* no CC slot (the most lanes): the knob's entry alone, the first if there is one */
        const float *ent = (const float *)par;
        if (!n || par[0x20])
            return acc;
        return __builtin_fmaf(ent[1], ((swp & 1u) ? (const float *)orig[0] : *(const float *const *)ent)[1], acc);
    }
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

/* a pad lane bound by its own slot's setup (on the cell's object that sounds: lr_setup_pad; lr_frame sends the setup
   again if + 0x29 ever moved with none sent) */
static inline __attribute__((always_inline)) int pad_ok(const struct lr_lane *l, const struct lle *e)
{
    return (e->kind == K_A || e->kind == K_B) && e->sowner == l->owner && e->starget == l->target &&
           e->sslot == l->slot;
}

/* The engine's pads, found as ccvis.c's engine_pad0 finds them (the players' table's last entry, two stages on: pad 0's
   Clip / Slicer part, its Sample part CELL_A after it, a pad every PAD_STEP, column by column; the chain is built at boot
   and never moves), checked the same way before it is followed. 0: anything out of place */
#define ENG_LAST_SEQ  0x12810u
#define STAGE_NEXT    0x10
#define PADS_VT       0x080d0890u
#define PAD_STEP      0x1390u
#define CELL_A        0xdc0u
#define A_FX1_GAIN    0x558           /* a part's FX 1 send gain, FX 2's after it: event 0x39 sets both of the cell's parts */
#define B_FX1_GAIN    0xb84           /* (class A 0x0805affe / 0x0805aefe, class B 0x08067b9e / 0x08067d9c; its last 0 at a
                                         pad reset), and stock's two mix sites read them as they are (0x080599c4.. ->
                                         0x0805aa26 / 0x0805aa3e; 0x080687f8.. -> 0x08068bac / 0x08068c00): no smoothing */

static const uint8_t *stage(uint32_t p)
{
    p = *(const uint32_t *)p;
    return !(p & 3u) && p - 0xc0000000u < 0x4000000u - 0x15000u ? (const uint8_t *)p : 0;
}

/* the FX 1 / FX 2 gain (k 0 / 1) of cell q's fader, as the last block's event drain left it: what that block's mix used, or
   would have used had the pad sounded (the part that sounds the cell, + 0x29) */
static float fader12(const uint8_t *engine, unsigned q, unsigned k)
{
    const uint8_t *p = stage((uint32_t)engine + ENG_LAST_SEQ);
    if (p && (p = stage((uint32_t)p + STAGE_NEXT)) && (p = stage((uint32_t)p + STAGE_NEXT)) &&
        *(const uint32_t *)(const void *)p == PADS_VT) {
        p += ((q & 3u) * 4u + (q >> 2)) * PAD_STEP;
        p += p[PAD_ACTIVE] ? B_FX1_GAIN : CELL_A + A_FX1_GAIN;
        return ((const float *)(const void *)p)[k];
    }
    return 0.0f;
}

/* A send lane's hand in the block before this tick: the gain its mix had there (2, *snow the block it ran in), or, its pad
   silent then, the fader's gain (1): FX 1 / FX 2 the engine pad's; FX 3 / FX 4 fx34.c's, which the GUI task writes
   between blocks and that block's mix would have read as the tick before did (kg). first: the hand as a take begins */
static __attribute__((noinline)) int send_hand(const struct lr_lane *l, struct lle *e, unsigned mixed, int first,
                                               float *h, uint32_t *snow)
{
    const struct lr_state *st = lr_state();
    unsigned q = l->owner & 0xfu, k = l->target - P_FX1;
    float was = 0.0f;
    mixed = e->kind == K_SEND && mixed;
    if (k > 1u) {
        float g = ((const float *)(const void *)((const uint8_t *)st - J3_LREC + J3_FX34_G))[(l->target - P_FX3) * 16u + q];
        was = first || e->kind != K_SEND ? g : e->u.s.kg;
        e->u.s.kg = g;
        e->kind = K_SEND;
    } else if (!mixed)
        was = fader12(((const struct lre *)(const void *)st->eng)->engine, q, k);
    if (!mixed) {
        *h = was;
        return 1;
    }
    *h = e->u.s.sh;
    *snow = e->u.s.snow;              /* the take's clock as the mix saw it */
    return 2;
}

/* a macro's hand (K_MAC): where the bar, the knob or a CC sent it last, 0 .. 1 */
static inline __attribute__((always_inline)) float macro_hand(const struct lr_state *st, const struct lr_lane *l)
{
    const unsigned macro = (unsigned)mac_index(l->target) % MACS;
    return mac_hand(MAC((const uint8_t *)st - J3_LREC), macro);
}

/* the lane's hand as a take begins (pads: layer 0); 0: none known */
static int lane_hand(const struct lr_lane *l, struct lle *e, unsigned mixed, float *h, uint32_t *snow)
{
    if (is_send(l->target))
        return send_hand(l, e, mixed, 1, h, snow);
    if (e->kind == K_A || e->kind == K_B) {
        *h = lane_hand0(l, e);
        return 1;
    }
    if (e->kind == K_MAC) {
        *h = macro_hand(lr_state(), l);
        return 1;
    }
    return 0;
}

/* ---- knob takes (LR_LOOPS_KNOB). Pitch, Start, Length, Loop Start and Loop End have no knob entry in their sum: the
   knob is an int of the engine's pad, which stock's event 0x39 writes (class A, the table @0x0805a16c: Pitch 0x0805ad66
   str + 0x120, Start 0x0805ae6c + 0xf8, Length 0x0805adc6 + 0x104 and, for a value not 0, + 0x5c0 = 0, Loop Start
   0x0805adfa + 0xfc, Loop End 0x0805addc + 0x100 - their multisample-zone call runs only for an event + 4 of 1, and a
   knob turn sends 0; class B FUN_08067648: Pitch 0x08067a64 + 0xa80). A take of such a knob records that int; it plays
   by writing the int there as the event does, in the tick (before the block's events, as an event of that block), so
   the sound is stock's own for that setting. A manual change is the field holding something else than the take wrote:
   the take yields until its next start (with LR_GRACE as any free take), and the field already holds the hand. When the
   take stops (not playing, muted by nothing, Clear, freed, another source, the cell's other object) the hand's int goes
   back, unless the hand moved meanwhile. A CC slot on the same knob stays live on top (a take that only moves a CC is a
   CC take of the sum, as in 2.6) ---- */
#define KN_PITCH (0x120u / 4u)        /* lle.sb of a pad lane: its knob int's offset / 4 (class A), KN_B, 0 none */
#define KN_LEN (0x104u / 4u)          /* Length: + 0x5c0 = 0 too */
#define KN_B 0xffu                    /* class B's Pitch: + 0xa80 */
#define P_LEVEL 4u
#define KN_LEVEL 0xfeu                /* Level, either class: no int of its own (level_hand, level_on) */
#define PAD_LENFLAG 0x5c0

static unsigned kfield_of(unsigned target, int class_b)
{
    if (target == P_LEVEL)
        return KN_LEVEL;
    if (class_b)
        return target == 0x5c ? KN_B : 0u;
    return target == 0x5c ? KN_PITCH : target == 0x8f ? 0xf8u / 4u : target == 0x90 ? KN_LEN :
           target == 0x91 ? 0xfcu / 4u : target == 0x92 ? 0x100u / 4u : 0u;
}

/* (KN_LEVEL: no pointer to follow, its callers look first) */
static inline __attribute__((always_inline)) int32_t *kfield(const struct lle *e)
{
    unsigned s = e->sb;
    return s ? (int32_t *)(void *)(e->u.p.pad + (s == KN_B ? 0xa80u : s * 4u)) : 0;
}

/* K1 (KF_OWN: the int the take last wrote; else the knob as capture last saw it): class A keeps it in orig[1][0] (its
   one layer never uses [1]), class B in cbytes | voff << 16 (cbytes unused, voff class A's) */
static inline __attribute__((always_inline)) int32_t k1_get(const struct lle *e)
{
    if (e->sb == KN_B)
        return (int32_t)((uint32_t)e->cbytes | (uint32_t)e->voff << 16);
    return (int32_t)(uint32_t)e->u.p.orig[1][0];
}

static inline __attribute__((always_inline)) void k1_set(struct lle *e, int32_t v)
{
    if (e->sb == KN_B) {
        e->cbytes = (uint16_t)v;
        e->voff = (uint16_t)((uint32_t)v >> 16);
    } else
        e->u.p.orig[1][0] = (const uint8_t *)(uint32_t)v;
}

/* the knob set to v. From the tick (engine given): stock's own knob message, onto the engine's message list of this
   block - the list stock's audio task alone writes (FUN_080518dc's callers are all in its block function FUN_0804cb1c,
   and the GUI's knob turns and pad presses come through its mailbox, which the control tick moves onto this list
   @0x08053c76 after the tick ran): the control tick hands it to both of the cell's objects as it hands a hand's turn,
   after the notes already on the list and before the mailbox's, and each object's own handler sets the int in its
   event drain (Length's + 0x5c0, the other object's copy and its own work included), before the voices render. A
   slot setup (engine 0, inside the control tick): the int written straight away, as the handler would */
struct knob_msg {
    uint8_t type, _r[3];
    uint32_t z4, id, param;
    int32_t value;
    uint32_t z14;
};
static void knob_put(struct lle *e, int32_t *f, int32_t v, const uint8_t *engine)
{
    if (engine) {
        struct knob_msg m = {0x39, {0, 0, 0}, 0, *(const uint32_t *)(e->u.p.pad + PAD_ID), e->starget, v, 0};
        fw_post(engine, &m);
        return;
    }
    *f = v;
    if (e->sb == KN_LEN && v)
        e->u.p.pad[PAD_LENFLAG] = 0;  /* as stock's Length event (0x0805add4) */
}

/* the engine's mailbox (FUN_08051738): 64 messages of 24 bytes, read, written. The control tick moves every message in
   it onto this block's list after the tick (0x08053182..0x08053c88, to the last one), behind the take's own, and the
   event drain handles them there before the voices render. The last of them setting `target` of this pad (0x39: a
   turn, a touch, a CC on the knob, any set through the app): its value; 0: none */
#define MB_RD         0xdde0u
#define MB_WR         0xdde4u
#define MB_MSG        0xd7e0u

static const int32_t *coming(const uint8_t *engine, const uint8_t *pad, unsigned target)
{
    uint32_t r = *(const uint32_t *)(engine + MB_RD), w = *(const uint32_t *)(engine + MB_WR);
    const int32_t *v = 0;
    for (unsigned i = 0; r != w && i < 64u; i++, r++) {
        const uint32_t *m = (const uint32_t *)(engine + MB_MSG + (r & 63u) * 24u);
        if (*(const uint8_t *)m == 0x39u && m[2] == *(const uint32_t *)(pad + PAD_ID) && (m[3] & 0xffffu) == target)
            v = (const int32_t *)m + 4;
    }
    return v;
}

/* the hand's knob int: the field, or (the take writing it, untouched since) the hand's own, kept in href. A set of the
   knob in a block the take plays is seen by its message (knob_free, level_on), not by its value: it may be the very one
   the take has there */
static inline int32_t knob_hand(const struct lle *e, const int32_t *f)
{
    int32_t v = *f;
    return (e->kfl & KF_OWN) && v == k1_get(e) ? (int32_t)lr_fbits(e->href) : v;
}

static void attach(struct lre *g, unsigned k, struct lr_lane *l, struct lle *e, int on);
static void pad_mode(struct lr_lane *l, struct lle *e, int on);

/* ---- Level with Saturation on (2.7). The pad's Saturation object (its on byte first) then plays the knob, in dB at
   + 0x10, as its make-up gain (+ 0xc), and the knob's own entry of the sum holds 1.0 (0 dB): event 0x39, class A 4
   @0x0805af0a and Saturation 0xdb @0x0805aeac, class B 0x08067c84 / 0x08067d50. The hand is the knob in the sum's units
   either way (level_hand: the float the entry holds with Saturation off), so a take is the same with Saturation on, off or
   turned while it records. A free take plays in the sum while Saturation is off (as any); while it is on it writes the
   object as the event does (level_on), the entry left in the sum, the hand's dB kept aside: orig[1][0] the dB written
   (K1), orig[0][0] the hand's (the entry is not swapped out then). Saturation's own event then finds the take's dB there
   and does the rest itself, in its block: one waiting in the engine's mailbox (moved onto the block's list after this
   tick) has the take write the object from this very block. The object is read by the mix after the block's events.
   2.6's takes (loops 1 / 2) play in the sum whatever Saturation is, as in 2.6 ---- */
#define SAT_A         0x560u          /* the object: a Sample part's, a Clip / Slicer part's (od.c) */
#define SAT_B         0xb8cu
#define SAT_DB        0x10
#define P_SAT         0xdbu

static inline uint8_t *sat_of(const struct lle *e) { return e->u.p.pad + (e->voff ? SAT_A : SAT_B); }

/* a Level of db in the sum's units: FUN_080609e0's own steps */
static float level_sum(float db)
{
    return db <= -64.0f ? 0.0f : db > 12.0f ? 1.1875f : __builtin_fmaf(db, 0.015625f, 1.0f);
}

/* the hand of a Level lane: h (hand_of) with the knob as Saturation holds it, and not as the take wrote it */
static __attribute__((noinline)) float level_hand(const struct lle *e, float h)
{
    const uint8_t *sat = sat_of(e);
    if (!*sat && !(e->kfl & KF_OWN))
        return h;
    const float *src = (e->swp & 1u) ? (const float *)e->u.p.orig[0][0] : *(const float *const *)e->u.p.par[0];
    uint32_t db = *(const u32a *)(sat + SAT_DB);
    if ((e->kfl & KF_OWN) && db == (uint32_t)e->u.p.orig[1][0])
        db = (uint32_t)e->u.p.orig[0][0];
    float k = level_sum(lr_bitsf(db));
    return same(h, src[1]) ? k : k + (h - src[1]);   /* (a CC still in the sum on top) */
}

/* the knob set to db, as event 0x39 sets it */
static void level_set(struct lle *e, uint32_t db)
{
    uint8_t *sat = sat_of(e);
    float k = 1.0f;
    *(u32a *)(sat + SAT_DB) = db;
    if (*sat)
        fw_makeup(sat, lr_bitsf(db));
    else
        k = level_sum(lr_bitsf(db));
    (*(float *const *)e->u.p.par[0])[1] = k;
    if (e->u.p.par[1])
        (*(float *const *)e->u.p.par[1])[1] = k;
}

/* the take stops writing it: the hand's dB back (unless the hand moved meanwhile), the lane in the sum again */
static __attribute__((noinline)) void level_off(struct lle *e)
{
    struct lr_lane *l = (struct lr_lane *)(void *)((uint8_t *)e - __builtin_offsetof(struct lr_lane, eng));
    struct lre *g = lre_of(lr_state());
    unsigned k = l->tag & 0xfu;
    pad_mode(l, e, 0);
    if (*(const u32a *)(sat_of(e) + SAT_DB) == (uint32_t)e->u.p.orig[1][0])
        level_set(e, (uint32_t)e->u.p.orig[0][0]);
    e->kfl &= (uint8_t)~KF_OWN;
    if (g->att >> k & 1u)
        attach(g, k, l, e, 1);            /* (its Amount) */
}

/* a Level lane's free take plays h in this block (play_on, every block: SWP_RATE, or nothing swapped out) */
static __attribute__((noinline)) void level_on(struct lre *g, struct lr_lane *l, struct lle *e, float h)
{
    if (!*sat_of(e) && !coming(g->engine, e->u.p.pad, P_SAT)) {   /* (Saturation's event comes in this block) */
        if (e->kfl & KF_OWN)
            level_off(e);
        pad_mode(l, e, 1);
        l->value = h;
        return;
    }
    uint32_t db = *(const u32a *)(sat_of(e) + SAT_DB);
    if (!(e->kfl & KF_OWN)) {
        pad_mode(l, e, 0);
        e->kfl |= KF_OWN;
        attach(g, l->tag & 0xfu, l, e, 1);   /* at Amount 0 (attach), its value what the screens show */
        pad_mode(l, e, 1);            /* the CC slots alone */
        e->u.p.orig[0][0] = (const uint8_t *)db;
        e->u.p.orig[1][0] = (const uint8_t *)~db;
    } else if (db != (uint32_t)e->u.p.orig[1][0])
        e->u.p.orig[0][0] = (const uint8_t *)db;   /* turned while the take takes the hand again (FL_GRACE) */
    float s = e->u.p.amt * h;
    int32_t v = s <= 0.0f ? -64000 : s >= 1.1875f ? 12000 : (int32_t)((s - 1.0f) * 64000.0f + (s < 1.0f ? -0.5f : 0.5f));
    uint32_t to = lr_fbits((float)v / 1000.0f);   /* whole mdB: the very float of the knob's event */
    if (to != db || to != (uint32_t)e->u.p.orig[1][0])
        level_set(e, to);
    e->u.p.orig[1][0] = (const uint8_t *)to;
    const int32_t *set = coming(g->engine, e->u.p.pad, P_LEVEL);
    if (set)                          /* the hand's from here on, whatever dB it is */
        e->u.p.orig[0][0] = (const uint8_t *)lr_fbits((float)*set / 1000.0f);
    l->value = h;
}

/* the knob take stops writing: the hand's int back (unless the hand moved meanwhile); engine: as knob_put */
static __attribute__((noinline)) void knob_off(struct lle *e, const uint8_t *engine)
{
    if (!(e->kfl & KF_OWN))
        return;
    if (e->sb == KN_LEVEL && e->kind != K_SEND) {
        level_off(e);
        return;
    }
    unsigned twin = e->kfl & KF_TWIN;
    e->kfl &= (uint8_t)~(KF_OWN | KF_TWIN);
    int32_t *f = e->kind != K_SEND ? kfield(e) : 0;
    if (!f)
        return;
    int32_t h = (int32_t)lr_fbits(e->href);
    if (*f == k1_get(e) && (twin || *f != h)) {
        knob_put(e, f, h, engine);
        if (!engine)
            e->kfl |= KF_OWN | KF_TWIN;
    }
    k1_set(e, engine ? h : *f);       /* (the message lands in this block's drain) */
}

/* a pad's record (its cell in the app: stock's store at its head): its sample's frames, u64, as stock's Pos page
   ranges its rows by them (FUN_08098fd0's ldrd @0x08099138) */
#define CELL_FRAMES   0x20

/* what the knob shows of a knob take playing v against the hand's h: the lane's value ccvis.c takes back to v (the
   setting + its scale x Amount x that value). Pitch: 12000 a unit. Start / Length / Loop Start / Loop End: the
   sample's frames a unit, whole frames towards 0, so the value aims at the middle of v's frame and its last bit is set
   until those roundings give v itself */
static __attribute__((noinline)) float knob_shown(const struct lle *e, int32_t v, int32_t h)
{
    float a = e->u.p.amt;
    int32_t d = v - h;
    if (!d || a == 0.0f)
        return 0.0f;
    if (e->sb == KN_PITCH || e->sb == KN_B)
        return (float)d / (12000.0f * a);
    unsigned p = e->sowner & 0xfu;
    const uint32_t *fr = (const uint32_t *)(APP_PADS + (p >> 2) * 0xf0u + (p & 3u) * 0x30u + CELL_FRAMES);
    if (fr[1] || fr[0] - 1u >= 0x3fffffffu)
        return 0.0f;                  /* no sample */
    float f = (float)(int32_t)fr[0], s = ((float)d + (d < 0 ? -0.5f : 0.5f)) / (f * a);
    for (unsigned i = 0; i < 4u; i++) {
        int32_t g = (int32_t)(f * (a * s));
        if (g == d)
            break;
        s = lr_bitsf(lr_fbits(s) + ((g < d) == (d > 0) ? 1u : 0xffffffffu));   /* further from 0, or nearer */
    }
    return s;
}

/* ---- attach ---- */
#define LEVEL_OWN(e) ((e)->sb == KN_LEVEL && ((e)->kfl & KF_OWN))   /* a Level take writing Saturation's object */

/* lane l off slot `slot` of one parameter object, only if its entry still holds it: a source of the engine's own (the ducks,
   pitch bend, a CC: FUN_0804e890) is attached to the pad before the pad's slot setup takes the lane off */
static void unhook(void *par, const struct lr_lane *l, unsigned slot)
{
    if (((const void *const *)par)[2u * slot + 2u] == (const void *)l)
        fw_attach(0.0f, par, 0, (int)slot);
}

static void attach(struct lre *g, unsigned k, struct lr_lane *l, struct lle *e, int on)
{
    uint32_t bit = 1u << k;
    if (e->kind == K_A || e->kind == K_B) {
        if (!on) {
            pad_mode(l, e, 0);
            l->value = 0.0f;
        }
        const void *src = l;
        float amt = on && l->loops != LR_LOOPS_KNOB && !LEVEL_OWN(e) ? e->u.p.amt : 0.0f;   /* a knob take: on the slot
                                                   at Amount 0 (+0 x its shown value: the sum as without it, +0 never
                                                   meets a -0 accumulator there), its value the knob's display (ccvis.c) */
        on ? fw_attach(amt, e->u.p.par[0], src, e->sslot) : unhook(e->u.p.par[0], l, e->sslot);
        if (e->kind == K_B) {
            if (e->u.p.par[1])        /* (the Slice knob: one object) */
                on ? fw_attach(amt, e->u.p.par[1], src, e->sslot) : unhook(e->u.p.par[1], l, e->sslot);
        }
        else {                        /* every voice of the pad, idle ones too: FUN_0805623c copied the old source into
                                         each, and stock copies again only when the pad's generation (+ 0x4e8) moved
                                         (0x0805884c), which fw_attach does not move: an idle voice reused for the same
                                         pad keeps its copy. A voice that goes to another pad is reset there (+ 4 the
                                         new id, + 0x4e4 0: 0x080587c8..0x080587d0) and copies afresh at its note */
            uint8_t *pool = *(uint8_t **)(e->u.p.pad + PAD_VOICES);
            uint32_t id = *(const uint32_t *)(e->u.p.pad + PAD_ID);
            for (unsigned v = 0; pool && v < VOICES; v++) {
                uint8_t *vc = pool + v * VOICE_SIZE;
                if (*(const uint32_t *)(vc + 4) == id)
                    on ? fw_attach(amt, vc + e->voff, src, e->sslot) : unhook(vc + e->voff, l, e->sslot);
            }
        }
    }
    g->att = on ? g->att | bit : g->att & ~bit;
}

/* ---- the arena's chunks (liverec.h struct lr_arena) ---- */
static inline int pinned(const struct lr_arena *a, unsigned b)
{
    unsigned pin = a ? a->pin : 0u;
    return pin && (((pin & 1u) && a->pinb[0] == b) || ((pin & 2u) && a->pinb[1] == b));
}

/* the audio task lets go of buffer b's chunks for a take of n events: into `defer` while a reader holds a pin (it may
   be reading them), else into `free`. The readers pin and unpin in a critical section, which the audio task never runs
   inside of: this is whole on either side of a pin change. list[b] is left as it is (a pinned reader may still walk
   it; nothing reads past a buffer's events, and a buffer's next capture writes its list as it takes chunks) */
static void chunks_let_go(struct lr_arena *a, unsigned b, unsigned n)
{
    if (!a || n <= LR_CAP || b >= LR_BUFS)
        return;
    unsigned nc = (n - LR_CAP + LR_CHUNK - 1u) / LR_CHUNK;
    uint32_t m0 = 0, m1 = 0;
    for (unsigned j = 0; j < nc && j < LR_CHUNKS; j++) {
        unsigned c = a->list[b][j];
        if (c < 32u)
            m0 |= 1u << c;
        else if (c < LR_CHUNKS)
            m1 |= 1u << (c - 32u);
    }
    uint32_t *to = a->pin ? a->defer : a->free;
    __atomic_fetch_or(&to[0], m0, __ATOMIC_SEQ_CST);
    __atomic_fetch_or(&to[1], m1, __ATOMIC_SEQ_CST);
}

int lr_chunk_take(struct lr_arena *a)
{
    for (unsigned w = 0; a && w < 2u; w++) {
        uint32_t m = __atomic_load_n(&a->free[w], __ATOMIC_SEQ_CST);
        while (m) {
            uint32_t bit = m & (0u - m);
            if (__atomic_compare_exchange_n(&a->free[w], &m, m & ~bit, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST))
                return (int)(w * 32u + (unsigned)__builtin_ctz(bit));
        }
    }
    return -1;
}

void lr_chunks_free(struct lr_arena *a, unsigned b, unsigned n)
{
    if (!a || n <= LR_CAP || b >= LR_BUFS)
        return;
    unsigned nc = (n - LR_CAP + LR_CHUNK - 1u) / LR_CHUNK;
    for (unsigned j = 0; j < nc && j < LR_CHUNKS; j++) {
        unsigned c = a->list[b][j];
        if (c < LR_CHUNKS)
            __atomic_fetch_or(&a->free[c >> 5], 1u << (c & 31u), __ATOMIC_SEQ_CST);
    }
}

void lr_pin(struct lr_arena *a, unsigned r, unsigned b)
{
    if (!a || r > 1u)
        return;
    fw_crit_in();
    a->pinb[r] = (uint8_t)b;
    a->pin |= (uint8_t)(1u << r);
    fw_crit_out();
}

void lr_unpin(struct lr_arena *a, unsigned r)
{
    if (!a || r > 1u)
        return;
    fw_crit_in();
    a->pin &= (uint8_t)~(1u << r);
    a->pinb[r] = 0xff;
    if (!a->pin) {
        a->free[0] |= a->defer[0];
        a->free[1] |= a->defer[1];
        a->defer[0] = a->defer[1] = 0;
    }
    fw_crit_out();
}

static void lane_free(struct lr_arena *a, struct lr_lane *l)
{
    l->bound = LR_FREE;
    l->gen = (uint8_t)((l->gen + 1u) & 0x7fu);   /* the code's 7 bits (LR_GEN) */
    if (l->take == LR_TAKE) {
        l->take = LR_EMPTY;
        DMB();
        chunks_let_go(a, l->buf, l->count);
    }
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

static void cancel(struct lr_state *st, struct lr_pool *p, struct lr_arena *a)
{
    struct lre *g = lre_of(st);
    for (uint32_t m = g->touch; m; m &= m - 1u) {
        struct lr_lane *l = &p->lane[__builtin_ctz(m)];
        struct lle *e = lle_of(l);
        l->ui &= (uint8_t)~(LR_U_TOUCHED | LR_U_FULL);
        chunks_let_go(a, e->cbuf, e->ccount);
        e->ccount = 0;
        e->kfl &= (uint8_t)~KF_CAP;
    }
    g->touch = 0;
    g->full = 0;
    st->progress = 0;
    phase_set(st, LR_P_IDLE);
}

static inline struct lr_ev *ev_at(struct lr_pool *p, struct lr_arena *a, unsigned b, unsigned i)
{
    return lr_ev_at(p, a, b, i);
}

/* the take ends at block `end`: every lane recorded in it gets a free take of T = end - tstart blocks, anchored at
   `end` (that block plays its position 0) */
static void commit(struct lr_state *st, struct lr_pool *p, struct lr_arena *a, int64_t end)
{
    struct lre *g = lre_of(st);
    int64_t d = end - g->tstart;
    uint32_t T = d < 1 ? 1u : d >= (int64_t)LR_LEN_MAX ? LR_LEN_MAX : (uint32_t)d;
    uint32_t start = mod_s64(end, T);
    for (uint32_t m = g->touch; m; m &= m - 1u) {
        unsigned k = (unsigned)__builtin_ctz(m);
        struct lr_lane *l = &p->lane[k];
        struct lle *e = lle_of(l);
        l->ui &= (uint8_t)~(LR_U_TOUCHED | LR_U_FULL | LR_U_MUTED);
        if (l->bound != LR_BOUND || l->gen != e->tgen) {
            chunks_let_go(a, e->cbuf, e->ccount);   /* freed meanwhile: its capture goes */
            e->ccount = 0;
            e->kfl &= (uint8_t)~KF_CAP;
            continue;
        }
        unsigned n = e->ccount;
        while (n > 1u && ev_at(p, a, e->cbuf, n - 1u)->pos >= T)
            n--;
        l->take = LR_EMPTY;           /* off for the screens and the save while it changes */
        DMB();
        uint16_t old = l->buf;            /* the old take's buffer becomes a spare (none if it was its own) */
        unsigned oldn = l->count;
        l->buf = e->cbuf;
        e->cbuf = old;
        if (old != l->buf)
            chunks_let_go(a, old, oldn);
        l->count = (uint16_t)n;
        unsigned was = l->loops;
        l->loops = (uint8_t)((e->kfl & KF_CAP) ? LR_LOOPS_KNOB : LR_LOOPS_FREE);
        e->kfl &= (uint8_t)~KF_CAP;
        if ((was == LR_LOOPS_KNOB) != (l->loops == LR_LOOPS_KNOB) && (g->att >> k & 1u))
            attach(g, k, l, e, 0);    /* on its slot at the other Amount (a knob take's: 0): the tick puts it back */
        l->bind = (uint8_t)LR_SECS;
        l->len = T;
        l->start = start;
        l->mbind = g->mbind;
        l->mfrac = g->mfrac;
        e->anchor = end;
        e->cur = 0;
        e->lastk = 0;
        e->fl = (uint8_t)((e->fl & ~(FL_HREF | FL_WAITB | FL_NOHC)) | FL_GRACE);
        e->a0 = 0;
        DMB();
        l->take = LR_TAKE;
        l->serial++;
    }
    g->touch = 0;
    st->progress = 0;
    phase_set(st, LR_P_IDLE);
}

/* a buffer nobody holds (the spares: one per lane always, LR_SPARE more) and no reader has pinned, 0xffff none */
static unsigned spare(const struct lr_pool *p, const struct lr_arena *a, uint32_t touch)
{
    uint32_t held = 0;
    for (unsigned k = 0; k < LR_LANES; k++) {
        held |= 1u << (p->lane[k].buf < LR_BUFS ? p->lane[k].buf : 0u);
        if (touch >> k & 1u)
            held |= 1u << lle_of((struct lr_lane *)&p->lane[k])->cbuf;
    }
    for (unsigned r = 0; a && r < 2u; r++)
        if ((a->pin >> r & 1u) && a->pinb[r] < LR_BUFS)
            held |= 1u << a->pinb[r];
    for (unsigned b = 0; b < LR_BUFS; b++)
        if (!(held >> b & 1u))
            return b;
    return 0xffffu;
}

/* one event onto the capture (its 32 bits: a float hand, or a knob take's int): 0 kept; 1 no room (LR_TAKE_MAX, or no
   free chunk); 2 no arena yet. The arena is looked up only past LR_CAP events */
static int append(struct lr_pool *p, struct lle *e, uint32_t pos, uint32_t hb)
{
    unsigned n = e->ccount, b = e->cbuf;
    struct lr_arena *a = n >= LR_CAP ? lr_arena_of(p) : 0;
    if (n) {
        struct lr_ev *last = n <= LR_CAP ? &p->ev[b][n - 1u] : ev_at(p, a, b, n - 1u);
        if (pos < last->pos)
            pos = last->pos;          /* positions never fall: the later value wins there */
        if (last->pos == pos) {       /* two values at one position: the later one */
            *(u32a *)(void *)&last->h = hb;
            return 0;
        }
    }
    if (n >= LR_CAP) {
        if (n >= LR_TAKE_MAX)
            return 1;
        if (!a)
            return 2;
        unsigned i = n - LR_CAP;
        if (!(i & (LR_CHUNK - 1u))) {
            int c = lr_chunk_take(a);
            if (c < 0)
                return 1;
            a->list[b][i / LR_CHUNK] = (uint8_t)c;
        }
    }
    struct lr_ev *x = n < LR_CAP ? &p->ev[b][n] : ev_at(p, a, b, n);
    x->pos = pos;
    *(u32a *)(void *)&x->h = hb;
    e->ccount = (uint16_t)(n + 1u);
    return 0;
}

/* no chunk left: the old takes of the lanes touched in this take (silent, replaced at the commit) give theirs up */
static int steal(struct lr_state *st, struct lr_pool *p)
{
    struct lr_arena *a = lr_arena_of(p);
    int any = 0;
    for (uint32_t m = lre_of(st)->touch; m; m &= m - 1u) {
        struct lr_lane *l = &p->lane[__builtin_ctz(m)];
        if (l->take == LR_TAKE && l->buf != lle_of(l)->cbuf && l->count > LR_CAP) {
            l->take = LR_EMPTY;
            DMB();
            chunks_let_go(a, l->buf, l->count);
            l->count = 0;
            l->serial++;
            any = 1;
        }
    }
    return any;
}

/* lane k's first change in this take: its capture buffer (its own; with an old take, a spare; none spare: in place, its
   old take gone - it never plays again). 0 = none (its buffer pinned by a reader: kept to there, LR_U_FULL) */
static int touch(struct lr_state *st, struct lr_pool *p, unsigned k, struct lr_lane *l, struct lle *e)
{
    struct lre *g = lre_of(st);
    unsigned b = l->buf;
    struct lr_arena *a = lr_arena_of(p);
    if (l->take == LR_TAKE || pinned(a, b)) {
        b = spare(p, a, g->touch);
        if (b == 0xffffu) {
            if (pinned(a, l->buf)) {
                l->ui |= LR_U_FULL;
                return 0;
            }
            b = l->buf;
            if (l->take == LR_TAKE) {
                l->take = LR_EMPTY;
                DMB();
                chunks_let_go(a, b, l->count);
                l->count = 0;
                l->serial++;
            }
        }
    }
    e->cbuf = (uint16_t)b;
    e->ccount = 0;
    e->tgen = l->gen;
    g->touch |= 1u << k;
    l->ui = (uint8_t)((l->ui & ~(LR_U_PLAYING | LR_U_MUTED | LR_U_FULL)) | LR_U_TOUCHED);
    l->value = 0.0f;                  /* the hand is heard */
    return 1;
}

/* an event, more room asked for if there is none (the touched lanes' old takes, the arena): 1 = no room, the take ends */
static int app(struct lr_state *st, struct lr_pool *p, struct lle *e, uint32_t pos, uint32_t hb)
{
    int r = append(p, e, pos, hb);
    if (r == 1 && steal(st, p))
        r = append(p, e, pos, hb);
    return r != 0;                    /* (2, no arena: no room for it, or neither the GUI nor the disk task ran since the
                                         take started, a second ago at least: the take ends where a buffer fills, REC
                                         goes off with it - no event is ever left out of a take that goes on) */
}

/* the take: record lane k's hand at take position pos. 1 = no room for it: the take ends in this block */
static __attribute__((noinline)) int capture_slow(struct lr_state *st, struct lr_pool *p, unsigned k,
                                                  struct lr_lane *l, struct lle *e, float h, uint32_t pos)
{
    struct lre *g = lre_of(st);
    if (e->fl & FL_NOHC) {            /* bound after the take began: its hand from here */
        e->fl &= (uint8_t)~FL_NOHC;
        e->hcap = h;
        return 0;
    }
    if (!(g->touch >> k & 1u)) {
        if (same(h, e->hcap))
            return 0;
        if (!touch(st, p, k, l, e)) {
            e->hcap = h;
            return 0;
        }
        append(p, e, 0, lr_fbits(e->hcap));
    } else if (l->ui & LR_U_FULL)
        return 0;
    if (same(h, e->hcap))
        return 0;
    e->hcap = h;
    return app(st, p, e, pos, lr_fbits(h));
}

/* the hand as it was (the most blocks): nothing to do */
static inline __attribute__((always_inline)) int capture(struct lr_state *st, struct lr_pool *p, unsigned k,
                                                         struct lr_lane *l, struct lle *e, float h, uint32_t pos)
{
    if (!(e->fl & FL_NOHC) && same(h, e->hcap))
        return 0;
    return capture_slow(st, p, k, l, e, h, pos);
}

/* the take, on a knob take's parameter (kfield f): the knob int first. Untouched, the knob moving first makes it a knob
   take (KF_CAP), a CC moving first a CC take of the sum (capture, as in 2.6); a knob take records the int at every
   change. A knob take of the lane's that was playing stops writing (the field holds the hand's turn) */
static __attribute__((noinline)) int kcapture(struct lr_state *st, struct lr_pool *p, unsigned k, struct lr_lane *l,
                                              struct lle *e, int32_t *f, float h, uint32_t pos)
{
    int32_t kh = knob_hand(e, f);
    if (e->fl & FL_NOHC) {            /* bound after the take began: its hand from here */
        if (!(e->kfl & KF_OWN))
            k1_set(e, kh);
        return capture_slow(st, p, k, l, e, h, pos);
    }
    if (lre_of(st)->touch >> k & 1u) {
        if (!(e->kfl & KF_CAP)) {
            k1_set(e, kh);            /* (a CC take: the knob followed, so the tick's quick test holds) */
            return capture(st, p, k, l, e, h, pos);
        }
        if ((l->ui & LR_U_FULL) || kh == k1_get(e))
            return 0;
        k1_set(e, kh);
        return app(st, p, e, pos, (uint32_t)kh);
    }
    int32_t ref = (e->kfl & KF_OWN) ? (int32_t)lr_fbits(e->href) : k1_get(e);
    if (kh == ref)
        return capture(st, p, k, l, e, h, pos);
    if (e->kfl & KF_OWN) {            /* a manual turn while its old knob take played: the field is the hand's now */
        e->kfl &= (uint8_t)~KF_OWN;
        k1_set(e, kh);
    }
    if (!touch(st, p, k, l, e)) {
        k1_set(e, kh);
        return 0;
    }
    e->kfl |= KF_CAP;
    append(p, e, 0, (uint32_t)ref);
    k1_set(e, kh);
    return app(st, p, e, pos, (uint32_t)kh);
}

/* ---- a free take's sequence place (the data a start aligned to the sequence needs; lre.sync 1 plays by it) ---- */
/* clock `bind` (0..15 a sequence, LR_BAR the bar)'s place in its loop: d of L ticks; 0: not playing */
static int seq_place(unsigned bind, const uint8_t *engine, uint32_t *d, uint32_t *L)
{
    int64_t now, base;
    if (!engine || !engine[E_PLAY])
        return 0;
    if (bind == LR_BAR) {
        now = *(const int64_t *)(engine + E_TICK);
        *L = LR_BAR_TICKS;
        *d = mod_s64(now, LR_BAR_TICKS);
        return 1;
    }
    uint8_t *seq = bind < 16u ? clk_seq(bind) : 0;
    if (!seq)
        return 0;
    uint32_t len = loop_len(seq);
    const uint8_t *pt = *(const uint8_t *const *)(seq + SEQ_PLAYING);
    if (!len || !pt)
        return 0;
    now = CLK->slot[bind].now;
    base = *(const int64_t *)(pt + PAT_BASE);
    *L = len;
    *d = now <= base ? 0u : now - base >= (int64_t)len ? len - 1u : (uint32_t)(now - base);
    return 1;
}

/* at the take's start: the longest playing loop (the longest sequence playing, lowest cell on a tie; none: the bar)
   and the take's place in it, x 65536 */
static void place_note(struct lre *g, const uint8_t *engine)
{
    unsigned best = 0xffu;
    uint32_t bestL = 0, d = 0, L = 0;
    for (unsigned i = 0; i < 16u; i++) {
        uint8_t *seq = clk_seq(i);
        uint32_t len = seq ? loop_len(seq) : 0u;
        if (len > bestL) {
            best = i;
            bestL = len;
        }
    }
    if (best == 0xffu)
        best = LR_BAR;
    g->mbind = 0xff;
    g->mfrac = 0;
    if (!seq_place(best, engine, &d, &L) || !L)
        return;
    uint32_t q = 0, r = d;            /* (d << 16) / L, exactly: no 64-bit division in bank 2 */
    for (unsigned i = 0; i < 16u; i++) {
        r <<= 1;
        q <<= 1;
        if (r >= L) {
            r -= L;
            q |= 1u;
        }
    }
    g->mbind = (uint8_t)best;
    g->mfrac = (uint16_t)q;
}

/* lre.sync 1: has the take's sequence reached where the take began? (its sequence not playing: start at once) */
static int b_reached(const struct lr_lane *l)
{
    struct lr_state *st = lr_state();
    uint32_t d, L;
    if (!st || !seq_place(l->mbind, lre_of(st)->engine, &d, &L))
        return 1;
    return (uint64_t)d * 65536u >= (uint64_t)l->mfrac * L;
}

/* the last event of buffer b (n events) at or before pos: a binary search (event 0 is at 0) */
static unsigned seek(struct lr_pool *p, struct lr_arena *a, unsigned b, unsigned n, uint32_t pos)
{
    unsigned lo = 0, hi = n - 1u;
    while (lo < hi) {
        unsigned mid = (lo + hi + 1u) >> 1;
        if (ev_at(p, a, b, mid)->pos <= pos)
            lo = mid;
        else
            hi = mid - 1u;
    }
    return lo;
}

/* a free take past one buffer: the cursor at most 8 events a block, else a binary search */
static __attribute__((noinline)) int play_long(struct lr_pool *p, struct lr_lane *l, struct lle *e, unsigned b,
                                               unsigned n, uint32_t pos, float *h)
{
    struct lr_arena *a = lr_arena_of(p);
    unsigned c = e->cur;
    (void)l;
    if (!a)
        return 0;
    if (c >= n || ev_at(p, a, b, c)->pos > pos || (c + 8u < n && ev_at(p, a, b, c + 8u)->pos <= pos))
        c = seek(p, a, b, n, pos);
    else
        while (c + 1u < n && ev_at(p, a, b, c + 1u)->pos <= pos)
            c++;
    e->cur = (uint16_t)c;
    *h = ev_at(p, a, b, c)->h;
    return 1;
}

/* a free take (loops LR_LOOPS_FREE, clock LR_SECS): its position now = blocks since its anchor, mod T. A loaded one
   starts where it is first played; a pasted copy in phase with its original (its start); waiting for its sequence's
   place (FL_WAITB) the knob alone. Within one buffer the cursor moves as 2.6's; past it at most 8 events a block, else a
   binary search puts it. Reached from play() only, past 2.6's own test (a call of its own: the 2.6 path's
   instructions stay its own) */
static __attribute__((noinline)) int play_free(struct lr_pool *p, struct lr_lane *l, struct lle *e, int64_t now,
                                               float hand, float *h)
{
    uint32_t T = l->len;
    unsigned n = l->count;
    int64_t d = now - e->anchor;
    int wrap = 0;
    if (e->sb == KN_LEVEL)            /* (a send's index is below) */
        hand = level_hand(e, hand);
    if (d < 0 || d >= (int64_t)T) {
        if (e->anchor == ANCHOR_NONE) {
            if (e->fl & FL_WAITB) {
                if (!b_reached(l))
                    return 0;         /* the knob alone until then */
                e->fl &= (uint8_t)~FL_WAITB;
                e->anchor = now;
            } else
                e->anchor = l->start == LR_START_NOW ? now : now - (int64_t)mod_s64(now - (int64_t)l->start, T);
        } else if (d >= (int64_t)T && d < 2 * (int64_t)T) {
            e->anchor += T;
            e->fl &= (uint8_t)~FL_GRACE;
        } else {
            e->anchor = now - (int64_t)mod_s64(d, T);
            e->fl &= (uint8_t)~FL_GRACE;
        }
        d = now - e->anchor;
        e->cur = 0;
        wrap = 1;
    }
    uint32_t pos = (uint32_t)d;
    if (wrap || !(e->fl & FL_HREF)) { /* its start: the take plays against the hand now */
        e->href = hand;
        e->fl |= FL_HREF;
        l->ui &= (uint8_t)~LR_U_MUTED;
    }
    if (!same(hand, e->href)) {
        if ((e->fl & FL_GRACE) && pos < LR_GRACE)
            e->href = hand;           /* just committed or restarted: the hand may still be settling */
        else
            l->ui |= LR_U_MUTED;      /* manual: the hand wins until the take's next start */
    }
    if (l->ui & LR_U_MUTED)
        return 0;
    unsigned b = l->buf < LR_BUFS ? l->buf : 0u, c = e->cur;
    if (n <= LR_CAP) {                /* within one buffer: 2.6's cursor */
        const struct lr_ev *ev = p->ev[b];
        if (c >= n || ev[c].pos > pos)
            c = 0;
        while (c + 1u < n && ev[c + 1u].pos <= pos)
            c++;
        e->cur = (uint16_t)c;
        *h = ev[c].h;
        return 1;
    }
    return play_long(p, l, e, b, n, pos, h);
}

/* a knob take's block (play, the tick's: its lane on its own slot's object, not recording it): its int as the take plays
   it, posted as stock's knob message (it lands in this block's event drain), or, not playing, the hand's int back. *h:
   the value the knob shows (knob_shown; the lane is on its slot at Amount 0: attach) */
static __attribute__((noinline)) int knob_free(struct lr_pool *p, struct lr_lane *l, struct lle *e, int64_t now,
                                               float *h)
{
    int32_t *kf = (e->kind == K_A || e->kind == K_B) && e->sb != KN_LEVEL ? kfield(e) : 0;
    const uint8_t *engine = lre_of(lr_state())->engine;
    float hv;
    int32_t kh = kf ? knob_hand(e, kf) : 0;
    if (!kf || !play_free(p, l, e, now, lr_bitsf((uint32_t)kh), &hv)) {
        if (e->kfl & KF_OWN)
            knob_off(e, engine);         /* the knob alone */
        return 0;
    }
    int32_t v = (int32_t)lr_fbits(hv);   /* (play_free set href to kh: the hand's int while it writes) */
    if (*kf != v)
        knob_put(e, kf, v, engine);
    e->kfl |= KF_OWN;
    const int32_t *set = coming(engine, e->u.p.pad, e->starget);
    k1_set(e, set ? ~*set : v);       /* a set of the knob lands after the take's write: from the next tick on the field is
                                         the hand's (knob_hand), whatever value it is */
    *h = knob_shown(e, v, kh);
    return 1;
}

/* a 2.6 take (loops 1 / 2): its position in its own clock */
static int play(const struct lr_pool *p, struct lr_lane *l, struct lle *e, int64_t now, float hand, float *h)
{
    uint32_t L = l->len, T = L * l->loops;
    if (!L || l->loops - 1u > 1u || !l->count)   /* 2.6's takes (loops 1 / 2) below, as in 2.6 */
        return l->loops == LR_LOOPS_FREE ? play_free((struct lr_pool *)p, l, e, now, hand, h) :
               l->loops == LR_LOOPS_KNOB ? knob_free((struct lr_pool *)p, l, e, now, h) : 0;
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

/* the LFO's Rate (9, and 10 while it is synced). Stock works a sounding voice's or layer's rate out from that sum at its
   note's start and when the knob is turned (event 0x39: class A 0x0805b530.., class B 0x08067e10.., FUN_0806ef50), not
   every block: a take that moves the sum has to say so. The tick posts a setup message of its own (LR_CODE_APPLY) onto
   the block's list, as knob_put posts a knob's: it comes back through lr_setup_pad, after the block's notes, as a hand's
   turn does, and lfo_apply has the rates worked out again. A synced LFO that runs free (Trig off) starts a note at the
   phase its rate gives (FUN_0806f018): there the take's new value (LFO_NEXT) waits for that message too, so the notes of
   its block start as they do under a hand's turn. Not for a 2.6 take on a Sample-type pad: there it plays as in 2.6 (a
   rate from the next note on; a Clear or another Source gives the sounding notes the knob's rate back, as any take).
   The message names no slot (LFO_NOSLOT: what envmod.c and seqsrc.c keep for the slot, an LFO 2 / 3 route, a MOD SEQ state,
   is not theirs to let go of for it). A slot setup that takes a take off its Rate (another Source) or changes its Amount
   works the rates out there and then (lfo_rates) */
#define IS_LFO_RATE(t) ((unsigned)(t) - 9u < 2u)
#define LFO_LIVE(l, e) ((e)->kind == K_B || LR_IS_FREE((l)->loops))
#define SWP_RATE      0x10u           /* lle.swp of such a lane while it plays (and of a Level's): play_on, every block */
#define LFO_NEXT(e)   ((e)->u.p.orig[1][(e)->sslot + 1u])   /* its bits (the lane's own slot: never swapped out) */
#define PAD_VLIST     0x2c            /* class A: its sounding voices, count at + 0x6c */
#define PAD_VCOUNT    0x6c
#define VOICE_LFO     0x4e8
#define B_LFO         0x350           /* class B: the first layer's */
#define LFO_NOSLOT    0xffffu         /* the message's target and slot */
#define LR_DROP       0x10u           /* in its Amount, with the lane: let go of it (lr_slot_env) */
#define PAD_LFOSET    0x428           /* the pad's LFO settings, class A / class B: + 5 Sync, + 8 Trig (u32) */
#define B_LFOSET      0x5b0

/* a pad lane's mode: the hand out of its parameter's sum (on: the take plays) or in (off: the knob alone) */
static void pad_mode(struct lr_lane *l, struct lle *e, int on)
{
    unsigned set = e->swp;
    if (on) {
        if (set || l->loops == LR_LOOPS_KNOB)
            return;                   /* (a knob take leaves the sum's entries live: its int is the knob) */
        unsigned want = (LEVEL_OWN(e) ? 0u : 1u) | (unsigned)(l->ccmask & ~(1u << e->sslot) & 7u) << 1;
        for (unsigned y = 0; y < (e->kind == K_B && e->u.p.par[1] ? 2u : 1u); y++)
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
    if (e->kind == K_B) {
        if (e->u.p.par[1])
            swap_par(e->u.p.par[1], set, e->u.p.orig[1], on);
    }
    else {                            /* every voice of the pad holds a copy of the parameter (idle ones too: attach) */
        uint8_t *pool = *(uint8_t **)(e->u.p.pad + PAD_VOICES);
        uint32_t id = *(const uint32_t *)(e->u.p.pad + PAD_ID);
        for (unsigned v = 0; pool && v < VOICES; v++) {
            uint8_t *vc = pool + v * VOICE_SIZE;
            if (*(const uint32_t *)(vc + 4) == id)
                swap_par(vc + e->voff, set, e->u.p.orig[0], on);
        }
    }
    if (IS_LFO_RATE(e->starget)) {
        lre_of(lr_state())->lfo |= (uint16_t)(1u << (l->tag & 0xfu));
        if (LFO_LIVE(l, e))
            set |= SWP_RATE;
    } else if (e->sb == KN_LEVEL && l->loops == LR_LOOPS_FREE)
        set |= SWP_RATE;                  /* level_on, every block */
    e->swp = (uint8_t)(on ? set : 0u);
}

/* the end of the tick: a message for each lane on an LFO Rate that began, stopped or moved in this block */
static __attribute__((noinline)) void lfo_tell(struct lre *g, struct lr_pool *p)
{
    uint32_t m = g->lfo;
    for (g->lfo = 0; m; m &= m - 1u) {
        unsigned k = (unsigned)__builtin_ctz(m);
        const struct lle *e = lle_of(&p->lane[k]);
        const struct lr_lane *l = &p->lane[k];
        if (e->kind == K_SEND || (e->voff && !LR_IS_FREE(l->loops) && l->bound == LR_BOUND && l->take == LR_TAKE))
            continue;
        struct knob_msg s = {0x3a, {0, 0, 0}, 0, *(const uint32_t *)(e->u.p.pad + PAD_ID), LFO_NOSLOT, LFO_NOSLOT,
                             LR_CODE_APPLY | k << 16};
        fw_post(g->engine, &s);
    }
}

/* one voice's / layer's rate from its sum as it is now, lane l's slot counted only while it holds the lane: a new Source
   there already is heard in the rate from the next note or turn on, as on a slot that never held a take */
static void lfo_rate1(uint8_t *lfo, uint8_t *par, const struct lr_lane *l, unsigned slot, const float *tempo)
{
    float *ent = (float *)(void *)(par + 8u * slot + 8u), amt = ent[1];
    if (*(const void *const *)(const void *)ent != (const void *)l)
        ent[1] = 0.0f;
    fw_lfo_rate(lfo, tempo, 1);
    ent[1] = amt;
}

/* the rate of the sounding voices / layers of lane l's pad worked out from the sum, as stock's handler of a turn does */
static __attribute__((noinline)) void lfo_rates(const struct lr_lane *l, const struct lle *e, const uint8_t *engine)
{
    uint8_t *pad = e->u.p.pad;
    float tempo = *(const float *)(engine + E_TEMPO);
    if (!e->voff) {                   /* class B */
        lfo_rate1(pad + B_LFO, e->u.p.par[0], l, e->sslot, &tempo);
        lfo_rate1(pad + B_LFO + LAYER_STEP, e->u.p.par[1], l, e->sslot, &tempo);
        return;
    }
    uint32_t n = *(const uint32_t *)(pad + PAD_VCOUNT);
    for (uint32_t i = 0; i < n && i < 16u; i++) {
        uint8_t *vc = *(uint8_t *const *)(pad + PAD_VLIST + 4u * i);
        lfo_rate1(vc + VOICE_LFO, vc + e->voff, l, e->sslot, &tempo);
    }
}

/* that message at pad (either of the cell's objects), lane l: the take's value in, if it still plays there, and the rates */
static __attribute__((noinline)) void lfo_apply(uint8_t *pad, struct lr_lane *l, const uint8_t *engine)
{
    const struct lle *e = lle_of(l);
    if (e->kind == K_SEND || e->u.p.pad != pad || !engine || !IS_LFO_RATE(e->starget))
        return;
    if (e->swp)
        l->value = lr_bitsf((uint32_t)LFO_NEXT(e));
    lfo_rates(l, e, engine);
}

/* a pad's take plays h in this block, its first (the hand out of the sum, the take's value in), or a knob take (its int is
   posted: only its value, for the screens), or a take on an LFO Rate (later: its value from lfo_apply on; in its first
   block the hand's own until then, at Amount 100 %), or on Level (level_on) */
static __attribute__((noinline)) void play_on(struct lre *g, struct lr_lane *l, struct lle *e, float hand, float h)
{
    if (e->sb == KN_LEVEL && l->loops == LR_LOOPS_FREE) {
        level_on(g, l, e, h);
        return;
    }
    if (!IS_LFO_RATE(e->starget) || !LFO_LIVE(l, e)) {
        pad_mode(l, e, 1);
        l->value = h;
        return;
    }
    const uint8_t *set = e->u.p.pad + (e->kind == K_B ? B_LFOSET : PAD_LFOSET);
    int later = e->starget == 10u && set[5] && !*(const uint32_t *)(set + 8) && same(e->u.p.amt, 1.0f);
    if (!e->swp) {
        l->value = hand;
        pad_mode(l, e, 1);
    }
    LFO_NEXT(e) = (const uint8_t *)lr_fbits(h);
    if (!same(l->value, h))
        g->lfo |= (uint16_t)(1u << (l->tag & 0xfu));
    if (!later)
        l->value = h;
}

/* the lane's entry is gone from its parameter: stock reset the pad (its event 0x40: another pad pasted over it) and sends it
   its settings afresh, the other slots' setups with them, none for this one */
static inline int lane_lost(const struct lr_lane *l, const struct lle *e)
{
    return ((const void *const *)e->u.p.par[0])[2u * e->sslot + 2u] != (const void *)l;
}

/* then the lane lets go: the hand's entries back, a knob's int and Saturation's gain as those settings have them, an LFO's
   rate worked out again (its slot no longer holds its code: lr_frame frees it, and any other lane of that pad's, in the next
   frame) */
static __attribute__((noinline)) void lost(struct lr_state *st, unsigned k, struct lr_lane *l, struct lle *e)
{
    struct lre *g = lre_of(st);
    attach(g, k, l, e, 0);
    e->kfl &= KF_CAP;
    g->gone = 1;
    st->serial++;
    l->ui &= (uint8_t)~LR_U_PLAYING;
    lfo_tell(g, (struct lr_pool *)(void *)((uint8_t *)(l - k) - __builtin_offsetof(struct lr_pool, lane)));
    e->kind = K_NONE;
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

/* a lane's hand as the take begins to read it (a send: its last mix, its fader if the pad is silent) */
static void hcap_init(struct lr_lane *l, struct lle *e)
{
    float h;
    uint32_t sn = 0;
    unsigned mixed = e->fl & FL_MIX;  /* fresh: the tick clears it for a lane in use, promote for a reserved one */
    if (lane_hand(l, e, mixed, &h, &sn)) {
        e->hcap = h;
        e->fl &= (uint8_t)~FL_NOHC;
        int32_t *f = e->kind != K_SEND ? kfield(e) : 0;
        if (f && e->sb == KN_LEVEL)
            e->hcap = level_hand(e, h);
        else if (f && !(e->kfl & KF_OWN))
            k1_set(e, *f);            /* a knob take's parameter: the knob as the take begins */
    } else
        e->fl |= FL_NOHC;             /* not known yet (its setup to come): read at its first block */
}

/* the REC press (or a pick while a take is armed or recording): every reserved lane bound, in this block; the GUI
   gives their slots the code (lr_frame convert) */
static void promote(struct lr_state *st, struct lr_pool *p, unsigned rec, uint32_t blk)
{
    struct lre *g = lre_of(st);
    uint32_t m = __atomic_exchange_n(&g->soft, 0u, __ATOMIC_SEQ_CST), any = 0;
    for (; m; m &= m - 1u) {
        unsigned k = (unsigned)__builtin_ctz(m);
        struct lr_lane *l = &p->lane[k];
        if (l->bound != LR_SOFT)
            continue;
        struct lle *e = lle_of(l);
        e->pend = 1;
        e->fl |= FL_NOHC;
        if ((e->fl & FL_MIX) && (e->kind != K_SEND || blk - e->u.s.snow > 1u))
            e->fl &= (uint8_t)~FL_MIX;    /* a send's last mix, if it was not this block's or the one before */
        if (rec)
            hcap_init(l, e);          /* joins the take recording: its hand from now */
        l->ui &= (uint8_t)~(LR_U_TOUCHED | LR_U_FULL);
        DMB();
        l->bound = LR_BOUND;
        __atomic_fetch_or(&st->used, 1u << k, __ATOMIC_SEQ_CST);
        any = 1;
    }
    if (any) {
        g->promo = 1;
        st->serial++;                 /* the screens: every cell looked at (lr_frame) */
    }
}

static void take_start(struct lr_state *st, struct lr_pool *p, int64_t tstart, unsigned fl)
{
    struct lre *g = lre_of(st);
    g->touch = 0;
    g->tstart = tstart;
    g->rec0 = (uint8_t)(fl & F_REC);
    st->pass = 0;
    st->bind = (uint8_t)LR_SECS;
    st->progress = 0;
    place_note(g, g->engine);
    for (uint32_t m = st->used; m; m &= m - 1u) {
        struct lr_lane *l = &p->lane[__builtin_ctz(m)];
        lle_of(l)->kfl &= (uint8_t)~KF_CAP;
        hcap_init(l, lle_of(l));
        l->ui &= (uint8_t)~(LR_U_TOUCHED | LR_U_FULL);
    }
    phase_set(st, LR_P_REC);
}

/* PLAY: every free take from its start (lre.sync 0), or from where its sequence reaches the take's place (1) */
static void restart(struct lr_state *st, struct lr_pool *p, int64_t blk)
{
    struct lre *g = lre_of(st);
    for (uint32_t m = st->used; m; m &= m - 1u) {
        struct lr_lane *l = &p->lane[__builtin_ctz(m)];
        if (l->take != LR_TAKE || !LR_IS_FREE(l->loops) || !l->len)
            continue;
        struct lle *e = lle_of(l);
        e->anchor = blk;
        l->start = mod_s64(blk, l->len);  /* a copy pasted from here plays in phase */
        e->cur = 0;
        e->fl = (uint8_t)((e->fl & ~(FL_HREF | FL_WAITB)) | FL_GRACE);
        l->ui &= (uint8_t)~LR_U_MUTED;
        if (g->sync && l->mbind != 0xffu && l->mfrac) {
            e->fl |= FL_WAITB;        /* its anchor set when its sequence gets there (play_free) */
            e->anchor = ANCHOR_NONE;
        }
    }
}

/* the knob alone (the tick, a take not playing): its hand's entries back, a knob take's int back */
static __attribute__((noinline)) void mode_off(struct lr_lane *l, struct lle *e, const uint8_t *engine)
{
    pad_mode(l, e, 0);
    if (e->kfl & KF_OWN)
        knob_off(e, engine);
}

/* ---- audio task: every block ---- */
static __attribute__((noinline)) void tick(const uint8_t *engine, uint8_t *j3);

/* seqsrc_tick, every block with LR_GATE open. `used` is cleared only by the audio task (a lane the GUI freed leaves it once it is off its
   parameter); with no lane in use or reserved the gate is closed (a load request then needs no answer: lr_lane_load) */
void lr_tick(const uint8_t *engine, uint8_t *j3)
{
    tick(engine, j3);
}

static void idle_check(struct lr_state *st)
{
    struct lre *g = lre_of(st);
    if (!st->used && !g->soft && st->load == LR_L_IDLE) {   /* the last lane gone: the next one starts from the flags
                                                              as they are */
        g->seeded = 0;
        if (st->phase)
            phase_set(st, LR_P_IDLE);
        LR_GATE((uint8_t *)st - J3_LREC) = 0;
    }
}

/* the take ends in block `end`: its last block (end - 1), which the tick that would read it never runs for, recorded
   first: a send's mix in it (its pad silent: its fader), a pad parameter's hand as that block rendered it (the hand read
   now) */
static __attribute__((noinline)) void takes_last(struct lr_state *st, struct lr_pool *p, int64_t end)
{
    struct lre *g = lre_of(st);
    uint32_t T = (uint32_t)(end - g->tstart);
    for (uint32_t m = st->used; m; m &= m - 1u) {
        unsigned k = (unsigned)__builtin_ctz(m);
        struct lr_lane *l = &p->lane[k];
        struct lle *e = lle_of(l);
        if (l->bound != LR_BOUND || !T)
            continue;
        if (!is_send(l->target)) {
            if (pad_ok(l, e)) {
                int32_t *f = kfield(e);
                float h = lane_hand0(l, e);
                if (e->sb == KN_LEVEL) {
                    h = level_hand(e, h);
                    f = 0;
                }
                if (f)
                    kcapture(st, p, k, l, e, f, h, T - 1u);
                else
                    capture(st, p, k, l, e, h, T - 1u);
            }
            continue;
        }
        float h;
        uint32_t snow = 0, pos = T - 1u;
        if (send_hand(l, e, e->fl & FL_MIX, 0, &h, &snow) == 2 && snow - (uint32_t)g->tstart < T)
            pos = snow - (uint32_t)g->tstart;
        capture(st, p, k, l, e, h, pos);
    }
}

/* REC in this block (an edge of the flags, or a take armed or running): the new phase; *tpos the take's position */
static __attribute__((noinline)) unsigned rec(struct lr_state *st, struct lr_pool *p, const uint8_t *engine, unsigned fl,
                                              unsigned pv, uint32_t *tpos)
{
    struct lre *g = lre_of(st);
    int64_t blk = blk_of(engine);
    unsigned ph = st->phase;
    int again = ((fl ^ pv) & F_REC) && (fl & pv & F_PLAY);   /* REC pressed while playing */
    int held_up = (fl & ~pv & F_HELD) && !(fl & F_PLAY);   /* REC pressed while stopped */
    if (fl & ~pv & F_PLAY)
        restart(st, p, blk);
    if (ph == LR_P_IDLE) {
        if (!(fl & F_REC2) && (st->used | g->soft)) {
            if ((fl & ~pv & F_REC) && (fl & F_PLAY)) {
                promote(st, p, 0, (uint32_t)blk);
                take_start(st, p, blk, fl);   /* the take starts in this very block */
                ph = LR_P_REC;
            } else if (held_up) {
                promote(st, p, 0, (uint32_t)blk);
                phase_set(st, LR_P_ARMED);
                ph = LR_P_ARMED;
            }
        }
    } else if (ph == LR_P_ARMED) {
        if (held_up || (fl & F_REC2)) {
            phase_set(st, LR_P_IDLE);
            ph = LR_P_IDLE;
        } else {
            if (g->soft)
                promote(st, p, 0, (uint32_t)blk);
            if (fl & F_PLAY) {        /* armed while stopped: the take starts in the block PLAY is seen */
                take_start(st, p, blk, fl);
                ph = LR_P_REC;
            }
        }
    } else if (again || (fl & ~pv & F_REC2) || !(fl & F_PLAY) || g->full) {
        if (!g->full)
            takes_last(st, p, blk);   /* the block before: the take's last block */
        commit(st, p, lr_arena_of(p), blk);   /* REC again, + 0x144, STOP, no room left in the block before: the take
                                                 is what came before this block */
        if (g->full || (again && (fl & F_REC) && !g->rec0))
            auto_stop((uint8_t *)engine);   /* no room, or the end press turned stock's note recording on: off */
        g->full = 0;
        ph = LR_P_IDLE;
    } else if (g->soft)
        promote(st, p, 1, (uint32_t)blk);   /* a pick while the take records joins it */
    if (ph >= LR_P_REC) {
        int64_t d = blk - g->tstart;
        *tpos = d < 0 ? 0u : d >= (int64_t)LR_LEN_MAX ? LR_LEN_MAX - 1u : (uint32_t)d;
    }
    return ph;
}

/* A macro's lane in this block: its hand is recorded, or its take gives the value macro.c goes to later in the block
   (mac_tick). It looks up again what the tick has at hand already: the pads' lanes do not pay for it */
static __attribute__((noinline)) void macro_lane(struct lr_lane *l)
{
    struct lr_state *st = lr_state();
    struct lre *g = lre_of(st);
    struct lr_pool *p = st->pool;
    struct lle *e = lle_of(l);
    const float hand = macro_hand(st, l);
    if (st->phase >= LR_P_REC) {
        const uint32_t position = (uint32_t)(blk_of(g->engine) - g->tstart);
        if (capture(st, p, l->tag & (LR_LANES - 1u), l, e, hand, position))
            g->full = 1;
    }
    const int replaying = l->take == LR_TAKE && !(l->ui & LR_U_TOUCHED);
    int64_t now;
    float value;
    if (replaying && clk_now(l->bind, g->engine, &now) && play(p, l, e, now, hand, &value)) {
        l->value = value;
        l->ui |= LR_U_PLAYING;
    } else {
        l->value = 0.0f;
        l->ui &= (uint8_t)~LR_U_PLAYING;
    }
}

static __attribute__((noinline)) void tick(const uint8_t *engine, uint8_t *j3)
{
    struct lr_state *st = (struct lr_state *)(j3 + J3_LREC);
    struct lre *g = lre_of(st);
    struct lr_pool *p = pool_ok(st);
    if (!p) {
        st->used = 0;
        g->soft = 0;
        st->load = st->load == LR_L_REQ ? LR_L_ACK : st->load;
        idle_check(st);
        return;
    }
    g->engine = engine;
    if (st->load == LR_L_REQ) {        /* a project load next: cancel the take, every lane off and free */
        struct lr_arena *a = lr_arena_of(p);
        if (st->phase)
            cancel(st, p, a);
        __atomic_exchange_n(&g->soft, 0u, __ATOMIC_SEQ_CST);
        uint32_t keep = 0;
        for (unsigned k = 0; k < LR_LANES; k++) {
            if (g->att >> k & 1u)
                attach(g, k, &p->lane[k], lle_of(&p->lane[k]), 0);
            if (lle_of(&p->lane[k])->kfl & KF_OWN)
                knob_off(lle_of(&p->lane[k]), engine);
            if (p->lane[k].bound == LR_LOADED)
                keep |= 1u << k;      /* the decoder's, for this load (it did not wait for this answer): kept */
            else if (p->lane[k].bound != LR_FREE)
                lane_free(a, &p->lane[k]);
        }
        st->used = keep;
        g->promo = 0;
        g->lfo = 0;                   /* (the pads are the load's) */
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
        if (st->phase)
            cancel(st, p, lr_arena_of(p));
        pv = fl;
    }
    unsigned ph = st->phase;
    uint32_t tpos = 0;
    if ((fl ^ pv) | ph)
        ph = rec(st, p, engine, fl, pv, &tpos);   /* an edge, or a take armed or running */
    /* the lanes (a clock read once for the lanes that follow it) */
    int64_t cnow = 0;
    unsigned cb = 0xffu, cok = 0;
    for (uint32_t m = st->used; m; m &= m - 1u) {
        unsigned k = (unsigned)__builtin_ctz(m), att = g->att >> k & 1u;
        struct lr_lane *l = &p->lane[k];
        struct lle *e = lle_of(l);
        if (l->take != LR_TAKE && !att && ph < LR_P_REC && !l->req && !(e->fl & FL_MIX) && l->bound == LR_BOUND)
            continue;                 /* an empty lane, no take recording, nothing asked: nothing to do */
        unsigned mixed = e->fl & FL_MIX;   /* a send's mix of the block before (it sets it again) */
        if (mixed)
            e->fl &= (uint8_t)~FL_MIX;
        if (l->req) {
            __atomic_fetch_and(&l->req, (uint8_t)~LR_R_CLEAR, __ATOMIC_SEQ_CST);
            unsigned had = l->take == LR_TAKE ? l->count : 0u;
            l->take = LR_EMPTY;
            DMB();
            chunks_let_go(lr_arena_of(p), l->buf, had);
            l->count = 0;
            if (e->kind == K_A || e->kind == K_B)
                pad_mode(l, e, 0);
            if (e->kfl & KF_OWN)
                knob_off(e, g->engine);
            l->value = 0.0f;
            l->ui &= (uint8_t)~(LR_U_PLAYING | LR_U_MUTED);
            l->serial++;
        }
        if (l->bound != LR_BOUND) {
            if (l->bound == LR_FREE) { /* freed by the GUI: off its parameter, its chunks back, out of `used` */
                if (att)
                    attach(g, k, l, e, 0);
                if (e->kfl & KF_OWN)
                    knob_off(e, g->engine);
                if (l->take == LR_TAKE) {
                    l->take = LR_EMPTY;
                    DMB();
                    chunks_let_go(lr_arena_of(p), l->buf, l->count);
                    l->count = 0;
                }
                l->ui = 0;
                l->value = 0.0f;
                __atomic_fetch_and(&st->used, ~(1u << k), __ATOMIC_SEQ_CST);
            }
            continue;
        }
        if (ph < LR_P_REC && l->take != LR_TAKE && !att)
            continue;                 /* an empty lane, no take recording: nothing to do */
        int pad = pad_ok(l, e);
        int want = pad && l->take == LR_TAKE;
        if (want != (int)att)
            attach(g, k, l, e, want);
        else if (att && lane_lost(l, e)) {
            lost(st, k, l, e);
            continue;
        }
        float h, hand = 0.0f;
        int have = 0;
        if (ph >= LR_P_REC && (pad || is_send(l->target))) {
            uint32_t snow = 0;
            int got = 1;
            if (pad)
                h = lane_hand0(l, e);
            else
                got = send_hand(l, e, mixed, 0, &h, &snow);
            if (got) {
                /* a pad: the hand read now is what the block before rendered (a knob turn or a CC lands in the
                   pad's event drain, after this tick); a send: the block its mix ran in, or the block before (no mix:
                   its fader's gain there) */
                uint32_t pos = tpos ? tpos - 1u : 0u, sd = snow - (uint32_t)g->tstart;
                int32_t *kf = pad ? kfield(e) : 0;   /* a knob take's parameter */
                int full;
                if (!pad && got == 2 && sd <= tpos)
                    pos = sd;
                if (!kf)
                    full = capture(st, p, k, l, e, h, pos);
                else if (e->sb == KN_LEVEL)
                    full = capture(st, p, k, l, e, level_hand(e, h), pos);
                else if (!(e->fl & FL_NOHC) && *kf == k1_get(e))   /* the knob as it was (K1: kcapture) */
                    full = (e->kfl & KF_CAP) ? 0 : capture(st, p, k, l, e, h, pos);
                else
                    full = kcapture(st, p, k, l, e, kf, h, pos);
                if (full)
                    g->full = 1;
                hand = h;
                have = pad;
            }
        }
        if (!pad || l->take != LR_TAKE || (l->ui & LR_U_TOUCHED)) {
            if (e->kfl & KF_OWN)
                knob_off(e, g->engine);   /* (its object as the knob take last wrote it) */
            if (pad) {
                pad_mode(l, e, 0);    /* recording it now (the hand is heard) */
                l->value = 0.0f;
                l->ui &= (uint8_t)~LR_U_PLAYING;
            } else if (!is_send(l->target)) {
                if (e->kind == K_MAC)
                    macro_lane(l);
                else
                    l->ui &= (uint8_t)~LR_U_PLAYING;
            }
            continue;                 /* the sends play in their mix (lr_send) */
        }
        if (e->swp && !pad_intact(e)) {   /* stock wrote a hand entry: manual */
            pad_mode(l, e, 0);
            l->ui |= LR_U_MUTED;
            have = 0;
        }
        if (l->bind != cb) {
            cb = l->bind;
            cok = (unsigned)clk_now(cb, g->engine, &cnow);
        }
        if (!have)
            hand = lane_hand0(l, e);
        if (cok && play(p, l, e, cnow, hand, &h)) {
            if ((uint8_t)(e->swp - 1u) < SWP_RATE - 1u)
                l->value = h;
            else
                play_on(g, l, e, hand, h);   /* its first block, a knob take, or an LFO's Rate */
            l->ui |= LR_U_PLAYING;
        } else {
            if (*(const uint16_t *)(const void *)&e->kfl)   /* swp or kfl: the hand back */
                mode_off(l, e, engine);
            l->value = 0.0f;
            l->ui &= (uint8_t)~LR_U_PLAYING;
        }
    }
    if (g->lfo)
        lfo_tell(g, p);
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
    if (l->bound != LR_BOUND || l->owner != LR_OWN_PAD(b >> 1) || l->target != target) {
        const uint8_t *eng = lre_of(st)->engine;
        if (l->bound == LR_SOFT && l->owner == LR_OWN_PAD(b >> 1) && l->target == target && eng) {
            struct lle *e = lle_of(l);    /* reserved (2.7): what the press needs to read the send in its block */
            e->kind = K_SEND;
            e->sb = (uint8_t)sb;
            e->u.s.sh = g;
            e->u.s.snow = (uint32_t)blk_of(eng);
            e->fl |= FL_MIX;
        }
        return g;
    }
    struct lle *e = lle_of(l);
    struct lre *q = lre_of(st);
    int64_t now;
    e->kind = K_SEND;
    e->sb = (uint8_t)sb;
    e->u.s.sh = g;
    e->fl |= FL_MIX;
    if (st->phase >= LR_P_REC && clk_now(LR_SECS, q->engine, &now))
        e->u.s.snow = (uint32_t)now;      /* the block this mix runs in */
    else
        e->u.s.snow = (uint32_t)q->tstart + 0x80000000u;   /* outside the take: never a position in it */
    float h;
    if (l->take != LR_TAKE || l->loops == LR_LOOPS_KNOB || (l->ui & LR_U_TOUCHED) || !clk_now(l->bind, q->engine, &now) ||
        !play(p, l, e, now, g, &h)) {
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
#define B_SLICE       0x4e            /* the Slicer's Slice knob: one object (stock's 0x4e case, 0x080672a0: the slot of
                                         pad + 0xac4 emptied, the source on pad + 0xa90), not a layer's */
#define B_SLICE_OBJ   0xa90
#define B_SLICE_OTHER 0xac4
static const struct {
    uint16_t target, param;           /* the first layer's parameter (envmod.c's table) */
} targets_b[] = {
    {2, 0x2b8}, {4, 0x2b8}, {0x11, 0x484}, {0x3c, 0x514}, {0x3e, 0x548}, {0x40, 0x57c}, {0x5c, 0x2f4}, {0x62, 0x26c},
    {200, 0x448}, {B_SLICE, B_SLICE_OBJ},
    {9, 0x608}, {10, 0x63c}, {11, 0x5d4},   /* 2.7: the layers' own LFO's Rate, synced Rate and Depth (stock attaches a CC
                                               and its mod sources there: FUN_08063ddc 0x08063f72, 0x08063f48, 0x08063f26) */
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
    if (l->bound != LR_BOUND || l->take != LR_TAKE || l->loops == LR_LOOPS_KNOB || !(l->ui & LR_U_PLAYING) ||
        (e->kind != K_A && e->kind != K_B) || e->cur >= l->count)
        return;
    if (hand) {
        float h = lane_hand0(l, e);
        if (!same(e->sb == KN_LEVEL && l->loops == LR_LOOPS_FREE ? level_hand(e, h) : h, e->href))
            return;
    }
    struct lr_arena *a = e->cur >= LR_CAP ? lr_arena_of(p) : 0;
    if (e->cur >= LR_CAP && !a)
        return;
    pad_mode(l, e, 1);
    lre_of(lr_state())->lfo &= (uint16_t)~(1u << (l->tag & 0xfu));   /* (another slot's setup: an LFO's rate stands) */
    l->value = lr_ev_at(p, a, l->buf < LR_BUFS ? l->buf : 0u, e->cur)->h;   /* a free take's event past its buffer:
                                                                              in the arena */
    if (!hand && (e->swp & SWP_RATE) && IS_LFO_RATE(e->starget))
        lfo_rates(l, e, lre_of(lr_state())->engine);   /* its own (an Amount turn): heard now, as a hand's turn */
    if (LEVEL_OWN(e) && *sat_of(e))
        level_on(lre_of(lr_state()), l, e, l->value);   /* (at the slot's Amount as it is now) */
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

/* lane k's slot holds another Source now: the lane off its parameter, the hand's settings and its LFO's rate back, in this
   block */
static __attribute__((noinline)) void let_go(struct lre *g, struct lr_pool *p, unsigned k)
{
    struct lr_lane *l = &p->lane[k];
    struct lle *e = lle_of(l);
    if (g->att >> k & 1u)
        attach(g, k, l, e, 0);
    if (e->kfl & KF_OWN)
        knob_off(e, 0);
    if (g->lfo >> k & 1u) {
        g->lfo &= (uint16_t)~(1u << k);
        lfo_rates(l, e, g->engine);
    }
    e->kind = K_NONE;
}

/* a slot message as the engine sees it first (seqsrc.c, FUN_080519e0's place), ENV, LFO 2 or LFO 3: envmod.c attaches those
   to a Clip / Slicer pad itself (env_mod_setup_b: no call of lr_setup_pad), so the slot's lane there is let go of by a
   message of our own (LFO_NOSLOT, LR_DROP) */
void lr_slot_env(const uint8_t *engine, const uint8_t *cmd)
{
    struct lr_state *st = lr_state();
    struct lr_pool *p = st ? pool_ok(st) : 0;
    unsigned target = *(const uint32_t *)(cmd + 0xc) & 0xffffu, slot = *(const uint32_t *)(cmd + 0x10) & 0xffffu;
    for (unsigned k = 0; p && k < LR_LANES; k++) {
        const struct lle *e = lle_of(&p->lane[k]);
        if (e->kind != K_B || e->starget != target || *(const uint32_t *)(e->u.p.pad + PAD_ID) != *(const uint32_t *)(cmd + 8))
            continue;
        if (e->sslot == slot) {
            struct knob_msg s = {0x3a, {0, 0, 0}, 0, *(const uint32_t *)(cmd + 8), LFO_NOSLOT, LFO_NOSLOT,
                                 LR_CODE_APPLY | (k | LR_DROP) << 16};
            fw_post(engine, &s);
        } else if (slot < 3u)
            p->lane[k].ccmask &= (uint8_t)~(1u << slot);   /* (another slot of its parameter: no CC any more) */
    }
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
    if (code == LR_CODE_APPLY) {      /* the tick's own (lfo_tell), or lr_slot_env's */
        unsigned k = *(const uint16_t *)(cmd + 0x16);
        if (p && !(k & LR_DROP))
            lfo_apply(pad, &p->lane[k & 0xfu], g->engine);
        else if (p && lle_of(&p->lane[k & 0xfu])->kind == K_B && lle_of(&p->lane[k & 0xfu])->u.p.pad == pad)
            let_go(g, p, k & 0xfu);
        return 1;
    }
    if (p)                            /* the slot's lane, if one had it: off the parameter (stock's or ours follows) */
        for (unsigned k = 0; k < LR_LANES; k++) {
            struct lle *e = lle_of(&p->lane[k]);
            if ((e->kind != K_A && e->kind != K_B) || e->sowner != owner || e->starget != target || e->u.p.pad != pad)
                continue;
            if (e->sslot == slot) {
                if (LR_IS_SRC(code) && LR_LANE(code) == k) {   /* the same lane set up again: nothing to hear between */
                    if (g->att >> k & 1u) {
                        if (e->swp || LEVEL_OWN(e))
                            own = k;
                        attach(g, k, &p->lane[k], e, 0);
                    }
                    e->kind = K_NONE;
                } else
                    let_go(g, p, k);
            } else if (e->swp) {          /* another slot of a playing take's parameter: its entries back first, then
                                             (lr_setup_end) out again with what the setup put there */
                pad_mode(&p->lane[k], e, 0);
                p->lane[k].value = 0.0f;
                if (slot < 3u)            /* a CC slot is part of the hand: as cc_mask will say (lr_frame, up to 16 frames
                                             later): a CC's slot given another Source is no hand's any more */
                    p->lane[k].ccmask = (uint8_t)((p->lane[k].ccmask & ~(1u << slot)) | (code >> 15) << slot);
                e->fl |= FL_RESUME;
                st->resume = 1;
            }
        }
    if (!LR_IS_SRC(code))
        return 0;
    uint8_t *par0 = 0, *par1 = 0;
    unsigned voff = 0;
    if (pf_ours(target)) {             /* 2.9, padfx.c: one object of its own, whatever the pad's class; kept out
                                          of stock's hands (seqsrc.c own_setup) */
        par0 = pdfx_par(owner & 0xfu, target);
        class_b = 1;
    } else if (!class_b) {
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
                if (target == B_SLICE) {
                    par1 = 0;
                    if (slot <= 2u)
                        fw_attach(0.0f, pad + B_SLICE_OTHER, 0, (int)slot);   /* as stock's 0x4e case */
                }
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
    struct lr_lane *l = LR_IS_PEND(code) ? (p ? lane_by_id(st, p, owner, target, slot) : 0) : lr_lane_of(code);
    if (!l || !pad[PAD_ACTIVE])
        return 1;                      /* the cell's silent object: stock sends every setup to both (class B, then A),
                                          so the lane binds to the one that sounds; a cellmode change sends them again */
    if (l->bound == LR_BOUND && (l->owner != owner || l->target != target || l->slot != slot))
        return 1;                      /* the lane is another slot's (a pasted pad's copy of the code): this slot plays
                                          nothing, as lr_send does for a send; the owner's take plays on */
    unsigned k = l->tag & 0xfu;
    struct lle *e = lle_of(l);
    if (g->att >> k & 1u)              /* still on another slot's parameter */
        attach(g, k, l, e, 0);
    unsigned kn = kfield_of(target, class_b);
    int32_t k1 = k1_get(e);           /* (kept by a knob take writing here: the same lane set up again) */
    int moved = (e->kfl & KF_OWN) && (e->u.p.pad != pad || e->sb != kn);
    if (moved) {                       /* its knob take's int was another object's */
        knob_off(e, 0);
        e->kfl &= (uint8_t)~(KF_OWN | KF_TWIN);
    }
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
    e->sb = (uint8_t)kn;
    if (kn)
        k1_set(e, k1);
    if (moved && kn && kn != KN_LEVEL && *kfield(e) == k1)
        *kfield(e) = (int32_t)lr_fbits(e->href);   /* this object had the take's messages too: the hand's int here as well */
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

/* The cells whose slots can have a lane: 0 .. 15 the pads (row * 4 + col), then MAC_CELL_NO, the project's EQ record with
   the macros' slots. The two functions below are the one place that knows: an owner is never masked into a pad */
#define LANE_CELLS    (MAC_CELL_NO + 1u)
#define CELL_NONE     (-1)
_Static_assert(MAC_CELL_NO == 16u && LR_OWN_PAD(MAC_CELL_NO) != LR_OWN_MAC, "the macros' cell comes after the 16 pads");

/* the cell that holds an owner's slots, CELL_NONE if it has none here */
static inline __attribute__((always_inline)) int cell_of_owner(unsigned owner)
{
    const unsigned pad = owner - LR_OWN_PAD(0);
    if (pad < MAC_CELL_NO)
        return (int)pad;
    return owner == LR_OWN_MAC ? (int)MAC_CELL_NO : CELL_NONE;
}

/* whose slots a cell holds: LR_OWN_PAD or LR_OWN_MAC */
static inline __attribute__((always_inline)) unsigned owner_of_cell(unsigned cell)
{
    return cell < MAC_CELL_NO ? LR_OWN_PAD(cell) : LR_OWN_MAC;
}

/* the slots a store holds, *n of them */
static inline __attribute__((always_inline)) const struct mslot *store_slots(const uint8_t *cell, unsigned *n)
{
    const struct mslot *e = *(const struct mslot *const *)(cell + CELL_MODS);
    *n = e ? *(const uint16_t *)(cell + CELL_MODS + 4) : 0u;
    if (*n > 32u)
        *n = 0;
    return e;
}

/* pad p's slots */
static const struct mslot *cell_slots(unsigned p, unsigned *n)
{
    return store_slots((const uint8_t *)APP_PADS + (p >> 2) * 0xf0u + (p & 3u) * 0x30u, n);
}

/* the macros' slots */
static const struct mslot *macro_slots(unsigned *n)
{
    return store_slots((const uint8_t *)MAC_STORE, n);
}

/* the slots of any of LANE_CELLS; what runs in every GUI frame for the pads calls cell_slots, as in 2.12 */
static const struct mslot *any_slots(unsigned cell, unsigned *n)
{
    return cell == MAC_CELL_NO ? macro_slots(n) : cell_slots(cell, n);
}

/* a macro has a slot that says LIVE REC (macro.c keeps a bit each): the macros' cell is worth a look */
static inline __attribute__((always_inline)) int macros_have_slots(const struct lr_state *st)
{
    return MAC((const uint8_t *)st - J3_LREC)->rec_slots;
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

/* a reservation goes (its slot let go of LR_CODE_PEND*); one the press bound meanwhile goes as a bound lane */
static void soft_drop(struct lr_state *st, unsigned k, struct lr_lane *l)
{
    uint32_t bit = 1u << k;
    if (__atomic_fetch_and(&lre_of(st)->soft, ~bit, __ATOMIC_SEQ_CST) & bit) {
        l->bound = LR_FREE;           /* in no mask: nothing of it reached the audio task's lanes */
        DMB();
        l->gen = (uint8_t)((l->gen + 1u) & 0x7fu);
    } else if (l->bound == LR_BOUND)
        gui_free(st, k, l);
}

/* a destination already has a bound lane (other than lane `self`) */
static int taken(const struct lr_pool *p, unsigned owner, unsigned target, unsigned self)
{
    for (unsigned k = 0; k < LR_LANES; k++)
        if (k != self && p->lane[k].bound == LR_BOUND && p->lane[k].owner == owner && p->lane[k].target == target)
            return 1;
    return 0;
}

/* the slot record of (owner, target, slot), 0 none */
static struct mslot *slot_rec(unsigned owner, unsigned target, unsigned slot, const struct mslot **all, unsigned *n)
{
    const int cell = cell_of_owner(owner);
    if (cell == CELL_NONE)
        return 0;
    struct mslot *e = (struct mslot *)any_slots((unsigned)cell, n);
    if (all)
        *all = e;
    for (unsigned i = 0; i < *n; i++)
        if (e[i].dest == target && (unsigned)e[i].slot == slot)
            return &e[i];
    return 0;
}

/* lane k's slot still holds its code (a lane that is not a cell's: yes); a lane the press bound counts while its slot
   still holds LR_CODE_PEND* (lr_frame gives it the code) */
static int holds(const struct lr_lane *l, unsigned k)
{
    unsigned n;
    if (cell_of_owner(l->owner) == CELL_NONE)
        return 1;
    const struct mslot *r = slot_rec(l->owner, l->target, l->slot, 0, &n);
    return r && (r->src == LR_CODE(k, l->gen) || (LR_IS_PEND(r->src) && lle_of((struct lr_lane *)l)->pend));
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

/* A lane the audio task does not look at yet becomes the slot's (owner, target, slot). A macro's has its engine side at
   once: it sits on no parameter. A pad's gets it from its slot's setup */
static void set_owner(struct lr_lane *l, unsigned owner, unsigned target, unsigned slot)
{
    l->owner = (uint16_t)owner;
    l->target = (uint16_t)target;
    l->slot = (uint8_t)slot;
    if (owner == LR_OWN_MAC)
        lle_of(l)->kind = K_MAC;
}

/* the CC slots beside a lane's own (cc_mask), looked up in its owner's cell */
static uint8_t cc_mask_of(unsigned owner, unsigned target)
{
    const int cell = cell_of_owner(owner);
    if (cell == CELL_NONE)
        return 0;
    unsigned count;
    const struct mslot *slots = any_slots((unsigned)cell, &count);
    return slots ? cc_mask(slots, count, target) : 0;
}

/* a cell as stock's slot message names it: a pad's row << 4 | column, the EQ record's own number */
static inline __attribute__((always_inline)) unsigned cell_in_message(unsigned cell)
{
    return cell < MAC_CELL_NO ? (cell >> 2) << 4 | (cell & 3u) : MAC_CELL;
}

static void slot_tell(unsigned c, unsigned target, unsigned slot)
{
    struct lr_setmsg m = {0x71, 0, 0, (uint16_t)cell_in_message(c), 0, (int32_t)(target << 16 | slot), 0, 0};
    fw_slot_set(APP, &m);
    if (pf_ours(target))
        pf_ask();                     /* (padfx.c may be asleep) */
}

/* a lane comes into use or is reserved (GUI or disk task): the tick runs from here. Not running until now, its record
   flags start as they are now, so a REC press in its very first block is an edge to it */
static void gate_on(struct lr_state *st)
{
    volatile uint8_t *gate = &LR_GATE((uint8_t *)st - J3_LREC);
    struct lre *g = lre_of(st);
    const uint8_t *engine = g->engine;
    if (!*gate && engine) {
        g->prev = (uint8_t)((engine[E_REC] ? F_REC : 0u) | (engine[E_HELD] ? F_HELD : 0u) |
                            (engine[E_PLAY] ? F_PLAY : 0u) | (engine[E_REC2] ? F_REC2 : 0u));
        DMB();
        g->seeded = 1;
    }
    DMB();
    *gate = 1;                        /* after the masks (the audio task clears it only with them 0) */
}

int lr_soft(uint32_t owner, unsigned target, unsigned slot, int a0)
{
    struct lr_state *st = lr_state();
    if (!st || st->load != LR_L_IDLE || slot > 2u)
        return 0;
    struct lr_pool *p = lr_pool(1);
    if (!p)
        return 0;
    struct lre *g = lre_of(st);
    for (unsigned k = 0; k < LR_LANES; k++) {   /* one take a destination */
        struct lr_lane *l = &p->lane[k];
        if ((l->bound != LR_BOUND && l->bound != LR_SOFT) || l->owner != owner || l->target != target)
            continue;
        if (l->bound == LR_SOFT) {
            unsigned n;
            const struct mslot *r = slot_rec(owner, target, l->slot, 0, &n);
            if (l->slot == slot)
                return 1;
            if (r && LR_IS_PEND(r->src))
                return 0;             /* another slot of the destination holds it */
            soft_drop(st, k, l);
        } else if (holds(l, k))
            return l->slot == slot;
        else
            gui_free(st, k, l);       /* its slot let go of it: it goes now */
    }
    uint32_t busy = g->att | g->touch | st->used | g->soft;
    for (unsigned k = 0; k < LR_LANES; k++) {
        struct lr_lane *l = &p->lane[k];
        if (l->bound != LR_FREE || (busy >> k & 1u))
            continue;
        l->take = LR_EMPTY;
        l->count = 0;
        l->ui = 0;
        l->req = 0;
        l->value = 0.0f;
        struct lle *e = lle_of(l);
        lle_fresh(e);                 /* its engine side from its slot's setup (lr_setup_pad, LR_CODE_PEND*) */
        set_owner(l, owner, target, slot);
        e->a0 = (uint8_t)(a0 != 0);
        l->ccmask = cc_mask_of(owner, target);
        l->serial++;
        DMB();
        l->bound = LR_SOFT;
        __atomic_fetch_or(&g->soft, 1u << k, __ATOMIC_SEQ_CST);
        gate_on(st);
        return 1;
    }
    return 0;
}

void lr_unsoft(uint32_t owner, unsigned target, unsigned slot)
{
    struct lr_state *st = lr_state();
    struct lr_pool *p = st ? pool_ok(st) : 0;
    struct lr_lane *l = p ? lane_by_id(st, p, owner, target, slot) : 0;
    if (!l)
        return;
    unsigned k = l->tag & 0xfu;
    if (l->bound == LR_SOFT)
        soft_drop(st, k, l);
    else
        gui_free(st, k, l);           /* the slot's lane goes with its Source (2.6: within 16 frames, lr_frame) */
}

int lr_soft_lane(uint32_t owner, unsigned target, unsigned slot)
{
    struct lr_state *st = lr_state();
    struct lr_pool *p = st ? pool_ok(st) : 0;
    struct lr_lane *l = p ? lane_by_id(st, p, owner, target, slot) : 0;
    return l ? (int)(l->tag & 0xfu) : -1;
}

int lr_restore0(uint32_t code)
{
    if (code == LR_CODE_PEND0)
        return 1;
    struct lr_lane *l = lr_lane_of(code);
    return l && lle_of(l)->a0 && l->take != LR_TAKE;
}

/* the slots holding LR_CODE_PEND* whose lane a press bound: the lane's code, its setup sent again (its engine side as
   it is), the page refreshed */
static void convert(struct lr_state *st, struct lr_pool *p)
{
    for (unsigned c = 0; c < LANE_CELLS; c++) {
        unsigned n;
        struct mslot *e = (struct mslot *)any_slots(c, &n);
        for (unsigned i = 0; i < n; i++) {
            if (!LR_IS_PEND(e[i].src) || (unsigned)e[i].slot > 2u)
                continue;
            struct lr_lane *l = lane_by_id(st, p, owner_of_cell(c), e[i].dest, (unsigned)e[i].slot);
            if (!l || l->bound != LR_BOUND || !lle_of(l)->pend)
                continue;
            e[i].src = (uint16_t)LR_CODE(l->tag & 0xfu, l->gen);
            lle_of(l)->pend = 0;
            slot_tell(c, e[i].dest, (unsigned)e[i].slot);
        }
    }
}

static void claim(struct lr_state *st, struct lr_pool *p)
{
    for (unsigned c = 0; c < LANE_CELLS; c++) {
        unsigned n;
        const struct mslot *e = any_slots(c, &n);
        for (unsigned i = 0; i < n; i++) {
            unsigned src = e[i].src;
            if (!LR_IS_SRC(src) || LR_LANE(src) >= LR_LANES || (unsigned)e[i].slot > 2u)
                continue;
            struct lr_lane *l = &p->lane[LR_LANE(src)];
            if (l->bound != LR_LOADED || l->gen != LR_GEN(src) || taken(p, owner_of_cell(c), e[i].dest, LR_LANE(src)))
                continue;
            set_owner(l, owner_of_cell(c), e[i].dest, (unsigned)e[i].slot);
            if (c == MAC_CELL_NO)
                lle_of(l)->fl |= FL_GRACE;   /* (the project's macro values come later in this frame: no hand's move) */
            l->ccmask = cc_mask(e, n, e[i].dest);
            DMB();
            l->bound = LR_BOUND;
        }
    }
    for (unsigned k = 0; k < LR_LANES; k++)
        if (p->lane[k].bound == LR_LOADED)
            gui_free(st, k, &p->lane[k]);
    for (unsigned c = 0; c < LANE_CELLS; c++) {   /* the slots saved waiting for a REC press ("lv."): reserved again */
        unsigned n;
        const struct mslot *e = any_slots(c, &n);
        for (unsigned i = 0; i < n; i++)
            if (LR_IS_PEND(e[i].src) && (unsigned)e[i].slot <= 2u &&
                lr_soft(owner_of_cell(c), e[i].dest, (unsigned)e[i].slot, e[i].src == LR_CODE_PEND0))
                slot_tell(c, e[i].dest, (unsigned)e[i].slot);
    }
}

/* lane l's identity moved to cell c's slot (target, slot): the audio task takes it off the old slot's parameter (its
   setup no longer matches), the slot's setup sent again binds it there */
static void rebind(struct lr_lane *l, unsigned c, const struct mslot *e, unsigned n, unsigned target, unsigned slot)
{
    l->bound = LR_LOADED;             /* the audio task leaves it alone while its identity changes */
    DMB();
    set_owner(l, owner_of_cell(c), target, slot);
    l->ccmask = cc_mask(e, n, target);
    DMB();
    l->bound = LR_BOUND;
}

/* A pasted pad (stock's COPY / PASTE copies the slot records) holds the original's LREC code: the copy gets a lane of its
   own with the same take, field by field, its chunks too (lr_clone), and its slot the new code; the original keeps its
   lane. Not enough free chunks for a long take: the copy waits (it shares the original's, plays nothing, reads "No
   lane") and is tried again. 1 = done */
static int lr_clone(struct lr_state *st, struct lr_pool *p, struct lr_lane *l, unsigned c, struct mslot *ms,
                    const struct mslot *e, unsigned n)
{
    struct lre *g = lre_of(st);
    uint32_t busy = g->att | g->touch | st->used | g->soft;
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
    uint8_t loops = l->loops, bind = l->bind, mbind = l->mbind;
    uint16_t mfrac = l->mfrac;
    uint32_t len = l->len, start = l->start;
    if (take == LR_TAKE && start == LR_START_NOW && len) {   /* a loaded free take playing since no PLAY: its start is
                                                                where it was first played, only the engine's anchor
                                                                says it (read twice: the audio task writes it) */
        const volatile int64_t *an = &lle_of(l)->anchor;
        int64_t a0 = *an, a1 = *an;
        if (a0 == a1 && a0 != ANCHOR_NONE)
            start = mod_s64(a0, len);
    }
    if (take == LR_TAKE && (!cnt || cnt > LR_TAKE_MAX || buf >= LR_BUFS || d->buf >= LR_BUFS))
        return 0;
    if (take != LR_TAKE)
        cnt = 0;
    struct lr_arena *a = 0;
    if (cnt > LR_CAP) {               /* a long take: chunks for the copy, the original's pinned while it is read */
        unsigned nc = (cnt - LR_CAP + LR_CHUNK - 1u) / LR_CHUNK;
        a = lr_arena_of(p);
        unsigned nf = 0;
        for (uint32_t m0 = a ? a->free[0] : 0u, m1 = a ? a->free[1] : 0u; m0 | m1; nf++)
            m0 ? (m0 &= m0 - 1u) : (m1 &= m1 - 1u);   /* free chunks (no popcount: no libgcc in bank 2) */
        if (!a || nf < nc)
            return 0;
        lr_pin(a, 1, buf);
        DMB();
        if (l->serial != s) {
            lr_unpin(a, 1);
            return 0;
        }
        for (unsigned j = 0; j < nc; j++) {
            int ch = lr_chunk_take(a);
            if (ch < 0) {
                lr_chunks_free(a, d->buf, LR_CAP + j * LR_CHUNK);
                lr_unpin(a, 1);
                return 0;
            }
            a->list[d->buf][j] = (uint8_t)ch;
        }
    }
    for (unsigned i = 0; i < cnt; i++) {
        const struct lr_ev *from = lr_ev_at(p, a, buf, i);
        struct lr_ev *to = lr_ev_at(p, a, d->buf, i);
        to->pos = from->pos;
        to->h = from->h;
    }
    DMB();
    if (a)
        lr_unpin(a, 1);
    if (l->serial != s) {
        lr_chunks_free(a, d->buf, cnt);
        return 0;                     /* committed, cleared or loaded meanwhile: the next visit */
    }
    d->take = LR_EMPTY;
    d->ui = 0;
    d->req = 0;
    d->value = 0.0f;
    d->loops = loops;
    d->bind = bind;
    d->len = len;
    d->start = start;
    d->mbind = mbind;
    d->mfrac = mfrac;
    d->count = (uint16_t)cnt;
    lle_fresh(lle_of(d));
    set_owner(d, owner_of_cell(c), ms->dest, (unsigned)ms->slot);
    d->ccmask = cc_mask(e, n, ms->dest);
    DMB();
    d->take = (uint8_t)(cnt ? LR_TAKE : LR_EMPTY);
    d->serial++;
    DMB();
    d->bound = LR_BOUND;
    __atomic_fetch_or(&st->used, 1u << k2, __ATOMIC_SEQ_CST);
    gate_on(st);
    ms->src = (uint16_t)LR_CODE(k2, d->gen);
    slot_tell(c, ms->dest, (unsigned)ms->slot);
    return 1;
}

/* a slot holding LR_CODE_PEND* with no lane reserved (none was free at its pick, a paste, a load): one now, if it can */
static __attribute__((noinline)) void pend_reserve(struct lr_state *st, struct lr_pool *p, unsigned owner,
                                                  const struct mslot *r)
{
    if ((unsigned)r->slot <= 2u && !lane_by_id(st, p, owner, r->dest, (unsigned)r->slot) &&
        lr_soft(owner, r->dest, (unsigned)r->slot, r->src == LR_CODE_PEND0))
        slot_tell((unsigned)cell_of_owner(owner), r->dest, (unsigned)r->slot);
}

/* The n slots e of cell c (owner's): a slot naming another slot's lane is a pasted copy. It gets a lane of its own with
   the take as it is now; if the original's slot let go of the lane first, the lane itself goes over to it, take and all.
   A slot holding LR_CODE_PEND* with no lane reserved (none was free, a paste, a load) is given one when it can be */
static inline __attribute__((always_inline)) void copies_in(struct lr_state *st, struct lr_pool *p, unsigned c,
                                                            unsigned owner, struct mslot *e, unsigned n)
{
    for (unsigned i = 0; i < n; i++) {
        unsigned src = e[i].src, k = LR_LANE(src);
        if (!LR_IS_SRC(src))
            continue;
        if (k >= LR_LANES || (unsigned)e[i].slot > 2u) {
            if (LR_IS_PEND(src))
                pend_reserve(st, p, owner, &e[i]);
            continue;
        }
        struct lr_lane *l = &p->lane[k];
        if (*(const u32a *)(const void *)&l->owner == (owner | (uint32_t)e[i].dest << 16) &&
            l->slot == (unsigned)e[i].slot)
            continue;                 /* its own (owner and target in one load), most of the time */
        if (l->bound != LR_BOUND || l->gen != LR_GEN(src) || taken(p, owner, e[i].dest, LR_LANES))
            continue;
        if (holds(l, k))
            lr_clone(st, p, l, c, &e[i], e, n);
        else {
            rebind(l, c, e, n, e[i].dest, (unsigned)e[i].slot);
            slot_tell(c, e[i].dest, (unsigned)e[i].slot);
        }
    }
}

/* the pads c .. end - 1 */
static inline __attribute__((always_inline)) void copies(struct lr_state *st, struct lr_pool *p, unsigned c,
                                                         unsigned end)
{
    for (; c < end; c++) {
        unsigned n;
        struct mslot *e = (struct mslot *)cell_slots(c, &n);
        copies_in(st, p, c, LR_OWN_PAD(c), e, n);
    }
}

/* the macros' slots */
static __attribute__((noinline)) void macro_copies(struct lr_state *st, struct lr_pool *p)
{
    unsigned n;
    struct mslot *e = (struct mslot *)macro_slots(&n);
    copies_in(st, p, MAC_CELL_NO, LR_OWN_MAC, e, n);
}

static __attribute__((noinline)) void copies_all(struct lr_state *st, struct lr_pool *p)
{
    copies(st, p, 0, MAC_CELL_NO);
    if (macros_have_slots(st))
        macro_copies(st, p);
}

/* the take state changed: the arena once a take runs (the disk task's pass asks too, lr_fileop); the slots whose lane
   a press bound get its code */
static __attribute__((noinline)) void frame_take(struct lr_state *st, struct lr_pool *p)
{
    if (st->phase != LR_P_IDLE && !p->_r[4] && !(p->_r[5] & 1u))
        lr_arena(1);
    if (lre_of(st)->promo) {
        lre_of(st)->promo = 0;
        DMB();
        convert(st, p);
    }
}

/* The slots e of the lane's cell: does the lane's own still hold its code (or wait for it)? Its CC slots read in the same
   pass */
static inline __attribute__((always_inline)) int slot_keeps(struct lr_lane *l, unsigned k, const struct mslot *e,
                                                            unsigned n)
{
    unsigned cc = 0;
    const struct mslot *own = 0;
    for (const struct mslot *z = e + n; e != z; e++)
        if (e->dest == l->target) {   /* (its own slot, and cc_mask's, in one pass) */
            if ((unsigned)e->slot == l->slot && !own)
                own = e;
            if ((e->src & 0x8000u) && (unsigned)e->slot < 3u)
                cc |= 1u << e->slot;
        }
    if (!own)
        return 0;
    if (own->src == LR_CODE(k, l->gen)) {
        l->ccmask = (uint8_t)cc;
        return 1;
    }
    return LR_IS_PEND(own->src) && lle_of(l)->pend;   /* bound by a press: its code comes with convert */
}

/* lane k, a macro's: free once its slot holds something else (a macro is never pasted: no copy to look for) */
static __attribute__((noinline)) void macro_lane_look(struct lr_state *st, unsigned k, struct lr_lane *l)
{
    unsigned n;
    const struct mslot *e = macro_slots(&n);
    if (!slot_keeps(l, k, e, n))
        gui_free(st, k, l);
}

/* lane k: still its slot's? its CC slots (one a frame; every one in the frame after a pad's lane had to let go: lost) */
static inline __attribute__((always_inline)) void lane_look(struct lr_state *st, struct lr_pool *p, unsigned k, unsigned rr)
{
    struct lr_lane *l = &p->lane[k];
    if (l->bound != LR_BOUND)
        return;                       /* (a reservation whose slot was rewritten without a pick - a paste over it -
                                         binds at the next press like any, then goes as an orphan here: its slot's new
                                         setup has taken its engine side off already) */
    const unsigned pad = l->owner - LR_OWN_PAD(0);
    if (pad >= MAC_CELL_NO) {
        if (l->owner == LR_OWN_MAC)
            macro_lane_look(st, k, l);
        return;
    }
    const struct lle *le = lle_of(l);
    if (!(rr & 0x30u) && (le->kind == K_A || le->kind == K_B) && !le->u.p.pad[PAD_ACTIVE]) {   /* (each lane every
                                                             64 frames) */
        slot_tell(pad, l->target, l->slot);   /* its object stopped sounding (+ 0x29 moved with no setup
                                                             sent again: class A event 0x40 @0x08059c68, class B
                                                             @0x08068440): the setup sent again binds the lane to the
                                                             one that sounds (lr_setup_pad) */
        return;
    }
    unsigned n;
    const struct mslot *slots = cell_slots(pad, &n);
    if (slot_keeps(l, k, slots, n))
        return;
    /* its slot holds something else now: a copy of the code elsewhere (a pasted pad not given a lane of its own yet)
       takes the lane over, take and all; else it goes */
    for (unsigned c = 0; c < MAC_CELL_NO; c++) {
        const struct mslot *f = cell_slots(c, &n);
        for (unsigned i = 0; i < n; i++)
            if (f[i].src == LR_CODE(k, l->gen) && (unsigned)f[i].slot <= 2u && !taken(p, LR_OWN_PAD(c), f[i].dest, k)) {
                rebind(l, c, f, n, f[i].dest, (unsigned)f[i].slot);
                slot_tell(c, f[i].dest, (unsigned)f[i].slot);
                return;
            }
    }
    gui_free(st, k, l);
}

static __attribute__((noinline)) void lanes_all(struct lr_state *st, struct lr_pool *p)
{
    lre_of(st)->gone = 0;
    DMB();
    for (unsigned k = 0; k < LR_LANES; k++)
        lane_look(st, p, k, 1u);
}

/* A copy waiting for its lane shares the original's take. 2.6: it must not see that take change first. A take changes
   only by a commit (the audio task, while a take is armed or recording: st->phase not idle), a Clear (lr_clear looks at
   every cell first), a load (every lane freed) or the slot changed (the lane goes over to the copy): so while a take is
   armed or recording, or the take state has just changed (st->serial), every cell is looked at every frame (the copy
   has its own lane from the first frame after the PASTE); otherwise one cell a frame, as 2.5 did. 2.7: the arena is
   taken once a take runs (the disk task's pass does the same, lr_fileop); the slots whose lane a press bound get its
   code */
static __attribute__((noinline)) void frame_run(struct lr_state *st, struct lr_pool *p)
{
    if (st->load != LR_L_IDLE)
        return;
    if (p->_r[0] != st->loads) {
        p->_r[0] = st->loads;
        claim(st, p);
    }
    unsigned rr = p->_r[1]++, k = rr & (LR_LANES - 1u);   /* one cell and one lane a frame */
    if (p->_r[3] != st->serial) {     /* the take state changed since the last idle frame (_r[3]: its serial then; a
                                         take starting, running, a press binding lanes all change it) */
        if (st->phase == LR_P_IDLE)
            p->_r[3] = st->serial;
        frame_take(st, p);
        copies_all(st, p);
        if (lre_of(st)->gone) {
            lanes_all(st, p);
            return;
        }
    } else {
        copies(st, p, k, k + 1u);
        if (k + 1u == MAC_CELL_NO && macros_have_slots(st))
            macro_copies(st, p);      /* the macros' cell after the last pad's */
    }
    lane_look(st, p, k, rr);
}

/* nothing in use or reserved and no load seen (or no pool): all a frame costs */
void lr_frame(void)
{
    struct lr_state *st = lr_state();
    struct lr_pool *p = st ? st->pool : 0;
    if (p && p->magic == LR_POOL_MAGIC && ((st->used | lre_of(st)->soft) || p->_r[0] != st->loads))
        frame_run(st, p);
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
        if ((l->bound == LR_BOUND || l->bound == LR_SOFT) && l->owner == owner && l->target == target)
            return l->bound == LR_BOUND && l->slot == slot ? LR_CODE(k, l->gen) : LR_CODE_NOLANE;   /* one take a
                                                                                                destination */
    }
    uint32_t busy = lre_of(st)->att | lre_of(st)->touch | st->used | lre_of(st)->soft;
    for (unsigned k = 0; k < LR_LANES; k++) {
        struct lr_lane *l = &p->lane[k];
        if (l->bound != LR_FREE || (busy >> k & 1u))
            continue;
        l->take = LR_EMPTY;
        l->count = 0;
        l->ui = 0;
        l->req = 0;
        l->value = 0.0f;
        lle_fresh(lle_of(l));         /* no engine side until the slot's setup binds it (lr_setup_pad) */
        set_owner(l, owner, target, slot);
        l->ccmask = cc_mask_of(owner, target);
        l->serial++;
        DMB();
        l->bound = LR_BOUND;
        __atomic_fetch_or(&st->used, 1u << k, __ATOMIC_SEQ_CST);
        gate_on(st);                  /* after `used` (the audio task clears it only with `used` 0) */
        return LR_CODE(k, l->gen);
    }
    return LR_CODE_NOLANE;
}

/* where macro.c reads a macro's take: its value and its flags, asked for once and read in every block */
const float *lr_lane_value(uint32_t code, const volatile uint8_t **ui)
{
    struct lr_lane *l = lr_lane_of(code);
    if (!l) {
        *ui = 0;
        return 0;
    }
    *ui = &l->ui;
    return &l->value;
}

/* what a macro's strip on Mute and Solo says of its take (macro.c strip_now): recording goes before armed */
unsigned mac_rec_mark(unsigned macro)
{
    const struct lr_state *st = lr_state();
    if (!st || !st->used)
        return 0;
    unsigned count, mark = 0;
    const struct mslot *slot = macro_slots(&count);
    for (const struct mslot *end = slot + count; slot != end; slot++) {
        if (slot->dest != mac_id(macro) || !LR_IS_SRC(slot->src))
            continue;
        const unsigned state = lr_ui_state(slot->src, LR_OWN_MAC, slot->dest, (unsigned)slot->slot);
        if (state == LR_UI_REC)
            return state;
        if (state == LR_UI_ARMED)
            mark = state;
    }
    return mark;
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
    struct lr_lane *l;
    struct lr_state *st = lr_state();
    if (LR_IS_PEND(code)) {           /* picked: its lane reserved (or bound by the press, its code to come) */
        struct lr_pool *p = st ? pool_ok(st) : 0;
        l = p ? lane_by_id(st, p, owner, target, slot) : 0;
        if (!l)
            return LR_UI_NOLANE;      /* none free, or no room for the pool */
    } else {
        l = lr_lane_of(code);
        if (!l || l->owner != owner || l->target != target || l->slot != slot)
            return LR_UI_NOLANE;      /* no lane, or another slot's (a pasted pad's copy of the code, not yet its own) */
    }
    if (l->ui & LR_U_TOUCHED)
        return LR_UI_REC;
    if (st->phase != LR_P_IDLE)
        return LR_UI_ARMED;
    if (l->take == LR_TAKE) {
        if (LR_IS_FREE(l->loops)) {
            lre_of(st)->secs = l->len;
            return LR_UI_SECS;
        }
        return l->loops == 2 ? LR_UI_LOOP2 : LR_UI_LOOP1;
    }
    return LR_UI_EMPTY;
}

uint32_t lr_ui_secs(void)
{
    struct lr_state *st = lr_state();
    return st ? lre_of(st)->secs : 0u;
}

/* ---- the arena (GUI or disk task) ---- */
struct lr_arena *lr_arena(int create)
{
    struct lr_pool *p = lr_pool(0);
    if (!p)
        return 0;
    struct lr_arena *a = lr_arena_of(p);
    if (a || !create)
        return a;
    uint32_t need = sizeof(struct lr_arena), mem = 0;
    fw_crit_in();                     /* the GUI and the disk task may both ask: one takes it */
    if (!p->_r[4] && !(p->_r[5] & 2u)) {
        if (HEAP_TOP > PERM_LOW && HEAP_TOP - PERM_LOW >= need + 16u + LR_MARGIN) {
            mem = fw_perm_alloc(need, 1);
            p->_r[5] = (p->_r[5] & ~1u) | 2u;
        } else
            p->_r[5] |= 1u;           /* no room: takes stay within LR_CAP events (a full buffer ends the take) */
    }
    fw_crit_out();
    if (!mem)
        return 0;
    a = (struct lr_arena *)mem;
    a->bytes = need;
    a->free[0] = 0xffffffffu;
    a->free[1] = (1u << (LR_CHUNKS - 32u)) - 1u;
    a->defer[0] = a->defer[1] = 0;
    a->pin = 0;
    a->pinb[0] = a->pinb[1] = 0xff;
    a->_r0 = 0;
    a->_r[0] = a->_r[1] = 0;
    for (unsigned i = 0; i < LR_BUFS * LR_CHUNKS; i += 4)
        *(uint32_t *)&a->list[0][i] = 0xffffffffu;
    DMB();
    a->magic = LR_ARENA_MAGIC;
    DMB();
    p->_r[4] = mem;
    p->_r[5] &= ~2u;
    return a;
}

/* ---- disk task ---- */
void lr_fileop(const uint8_t *mgr)
{
    struct lr_state *st = lr_state();
    if (!st)
        return;
    lr_xml_pass(st);
    uint32_t rd = *(const volatile uint32_t *)(mgr + 0x120), wr = *(const volatile uint32_t *)(mgr + 0x124);
    unsigned cmd = rd != wr ? ((const volatile uint8_t *)mgr)[0x20u + (rd & 15u) * 16u + 4u] : 0u;
    if (cmd == 0x22) {
        if (st->load == LR_L_IDLE)
            st->load = LR_L_REQ;      /* the audio task cancels and frees before the load reads a take */
    } else if (st->load != LR_L_IDLE) {
        st->loads++;
        DMB();
        st->load = LR_L_IDLE;
    } else if (st->phase != LR_P_IDLE) {
        struct lr_pool *p = pool_ok(st);
        if (p && !p->_r[4] && !(p->_r[5] & 1u))
            lr_arena(1);              /* a take runs: the arena, from whichever of the GUI and this task comes first */
    }
}

/* clipgrp.c: a grid whose takes have their lanes and that a project load stops before its pads claimed them: the lanes
   back, before that load reads its own takes (lr_fileop has asked the audio task to let go: it keeps an LR_LOADED one). 1 =
   it has not answered yet: again next pass. Once it has it leaves every lane alone until the load is over */
int lr_unload(void)
{
    struct lr_state *st = lr_state();
    struct lr_pool *p = st ? pool_ok(st) : 0;
    if (!p)
        return 0;
    if (st->load == LR_L_REQ && LR_GATE((uint8_t *)st - J3_LREC))
        return 1;
    for (unsigned k = 0; k < LR_LANES; k++)
        if (p->lane[k].bound == LR_LOADED) {
            lane_free(lr_arena_of(p), &p->lane[k]);
            __atomic_fetch_and(&st->used, ~(1u << k), __ATOMIC_SEQ_CST);
        }
    return 0;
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
    uint32_t busy = lre_of(st)->att | lre_of(st)->touch | st->used | lre_of(st)->soft;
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
        gate_on(st);
        return (int)k;
    }
    return -1;
}
