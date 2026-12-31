/*
 * Ratchets, the player (bank 2, CYBERBOX). The format is ratchet.h's: a note event whose +0x14 word holds 2, 4 or 8.
 *
 * A ratcheted note of length L plays rt_hits() hits evenly over L. Hit 1 is the note itself, played by stock's player
 * FUN_0805d1d8 as every note is: its PLAY condition (chance or A:B) is rolled there, once, by stock's own code, so
 * rand() is called exactly as often as before for every note. Whether hit 1 sounded is seen, not worked out again: a
 * note that sounds always posts a note-on to the engine's queue to the app (e + 0x15238) during that call: 0x11 on
 * PADS / KEYS (seq + 0x59 = 1), 0x50 and then 0x54 on MIDI (seq + 0x59 = 0; the mode setter at 0x0805ef80 sets
 * seq + 0x59 = (mode != 2)). Any of 0x11 / 0x50 / 0x54 counts, and nothing else the call does posts one of those
 * (the note-off of the same voice it may cut first posts 0x12 / 0x51 / 0x55). Each later hit k (1 <= k < n) plays
 * only if hit 1 did, and is played exactly as a note placed by hand at the note's time + round(k x L / n) would be:
 * through stock's player, of length L / n at the sequence's gate, same key, velocity and channel (PADS, KEYS and MIDI
 * alike), PLAY = ALWAYS.
 * L is in the sequence's own ticks: the event's length in tick mode, floor(length / 960) x the Step Len's ticks in
 * Step Mode (as the player scales it). At Step Len 1/64 a stored 8 plays as 4 (rt_hits).
 *
 * The one way in: seqfix.c's seq_play (bank 1) calls rt_play_b2 instead of the player's stock path, with bank 2 live:
 *   r0 = the sequence, r1 = &now (its frame), r4 = the sequence, r5 = a, r6 = b, r7 = the clock, and the player's
 *   fifth argument e in seq_play's frame at r1 + RT_E_OFS. test_ratchet.py reads seq_play in cave.elf and fails if
 *   the compiler ever moves any of these.
 * Returns 1 when the call is handled (MOD: stepmod.h stepmod_play; or the merge below played the block), 0 when bank 1
 * is to call the player itself, exactly as before (no ratchet pending or due in this call: the fast path, rt_fast: the
 * MOD test, this sequence's pending entries, and the next note's time, then its word only if it is due).
 *
 * The merge (only when a ratchet is pending or due): stock's notes and the pending hits are played in time order, one
 * player call each. A stock note is played by the player with the list's count capped just after it; a hit is played
 * by the player on a one-note copy of the playing pattern (the scratch below), swapped in at seq + 0xc20 for that call
 * only, whose loop start is the hit's time and whose gate is the pattern's / n. The audio task does not block in the
 * player (no RTOS call in it or in FUN_0805cef4 / FUN_0805d070 / FUN_0805f460 / FUN_0804f504), so nothing else sees
 * either change. Ties: a stock note first, then hits in the order their ratchets started.
 *
 * Pending hits are dropped when the sequence did not play the samples just before this call (stopped, paused, the
 * clock moved), when its playing pattern changed (stock turns its notes off there too), when the pattern's loop start
 * went back, or when a hit is more than one step late. (`now` itself may step back a little when Swing or the Groove
 * changes: a written-out note waits then, and so does a hit.) A hit waits while the engine's broadcast
 * queue (e + 4) or its queue to the app (e + 0x15238: pad lights, MIDI out) holds RT_QMAX messages or more:
 * FUN_0804f504 drops a message silently at 64, and a hit must never push out another note's. Both are emptied every
 * block, so a hit waits one block, unless the traffic stays that high (it is then dropped once a step late).
 * Up to RT_HITS ratchets sound at once (all sequences together); past that a ratcheted note plays as one plain note.
 * When the table is full, the entries of a sequence that did not play up to this block's start (stopped, switched to
 * MOD, its player no longer called) are dropped first: every sequence's call gets the engine's one clock (the tick
 * FUN_0805d8c4 hands each sequence its caller's), and a sequence that played the last block ends at this block's
 * start, so an entry that ends before it could never play again (its own next call would drop it).
 * Known limit: a ratchet with a PLAY condition whose hit 1 finds the app queue already full (64: FUN_0804f504 drops
 * its note-on there) is taken as not sounded, so its later hits do not play.
 */
#include <stdint.h>
#include "core/j3.h"
#include "seqs/ratchet.h"
#include "stepmod/stepmod.h"

#define FN(addr) ((addr) | 1u)
typedef void (*player_fn)(uint8_t *seq, const void *clock, int32_t a, int32_t b, uint32_t e);
typedef int64_t *(*steplen_fn)(int64_t *out, uint8_t *seq);
#define fw_player     ((player_fn)FN(0x0805d1d8))
#define fw_step_ticks ((steplen_fn)FN(0x0805cac0))     /* the playing pattern's step in ticks (Step Len, modulated) */

uint8_t *j3_block_b2(void);                          /* padshape.c */

#define SEQ_ID        0x18
#define SEQ_STEPMODE  0x5e       /* Step Mode: starts and lengths are 960 a step, scaled by the player */
#define SEQ_PAT       0xc20      /* -> the playing pattern state */
#define PAT_STEPLEN   0x00       /* Step Len, the index into 0x080eca6c (x 960 ticks): 10 = 1/16 .. 14 = 1/64 */
#define PAT_STEPS     0x04
#define PAT_GATE      0x08       /* float: the note's length x this */
#define PAT_LIST      0x0c
#define PAT_BASE      0x38       /* int64: this pass's loop start */
#define PAT_WORDS     (0x48 / 4)
#define EV_SIZE       0x18
#define STEP_EVENT    960u
#define CLOCK_POS     0x00       /* int64: the clock's sample position at this block's start */
#define Q_BCAST       0x4u       /* e + this: the broadcast queue (dest 0x400), drained every block */
#define Q_APP         0x15238u   /* e + this: the engine's queue to the app (pad lights, MIDI out) */
#define Q_COUNT       0x600u
#define RT_QMAX       48u
#define Q_SLOTS       64u        /* FUN_0804f504: messages of 0x18 B from the queue's start, the count at + Q_COUNT */
#define Q_MSG         0x18u
#define MSG_ON_PAD    0x11u      /* note-ons FUN_0805cef4 posts to e + Q_APP: PADS / KEYS; MIDI 0x50 then 0x54 */
#define MSG_ON_MIDI   0x50u
#define MSG_ON_ALT    0x54u

struct list {                    /* pattern + 0x0c */
    const uint16_t *h;           /* handles, sorted by start (14 bits) */
    uint32_t count, index, _r;
    uint8_t *const *pool;
};

struct rt_hit {
    int64_t t1;                  /* hit 1's time: start + loop start, in the player's ticks */
    int64_t base;                /* the pattern's loop start then */
    int64_t end;                 /* the clock's sample position at the end of its sequence's last call */
    uint8_t *seq;
    uint8_t *pat;                /* the pattern state it was played from */
    uint32_t span;               /* L, ticks */
    uint32_t len;                /* the event's length word */
    uint32_t ord;                /* the order the ratchets started in (two hits due at one tick: the first one's first) */
    uint16_t chan, pitch, vel;
    uint8_t n, k, sl, _r;        /* hits; the next one; the sequence's slot */
};
_Static_assert(sizeof(struct rt_hit) == 56, "struct rt_hit");

#define RT_HITS 24               /* <= 32: kept in bit masks */
#define RT_SLOTS 17              /* a sequence's slot: its cell (row << 2 | col), 16 for any other id */
struct rt {                      /* J3 + J3_RTPLAY (zeroed at boot) */
    uint32_t live;               /* the entries in use (bit = index in hit[]) */
    uint32_t ord;                /* the next ratchet's order number */
    uint32_t of[RT_SLOTS];       /* each slot's entries */
    uint32_t _r;
    uint32_t pat[PAT_WORDS];     /* the scratch pattern: one note at the hit's time */
    uint32_t ev[EV_SIZE / 4];    /* ... its note */
    uint8_t *pool;               /* ... its pool (-> ev) */
    uint16_t handle, _r1;        /* ... its one handle (0) */
    struct rt_hit hit[RT_HITS];
};
_Static_assert(sizeof(struct rt) <= J3_RTPLAY_BYTES, "struct rt outgrew its J3 slot");

#define RT_E_OFS 0x20            /* seq_play's frame: e at &now + this (test_ratchet.py pins it) */

__asm__(
    "    .text\n"
    "    .global rt_play_b2\n"
    "    .thumb_func\n"
    "    .type rt_play_b2, %function\n"
    "rt_play_b2:\n"
    "    push    {r0, r1, r4, lr}\n"   /* the sequence, &now (the same 16 B of stack as before) */
    "    mov     r2, r7\n"             /* the clock */
    "    ldr     r3, [r1, #0x20]\n"    /* e (RT_E_OFS; at rt_play_b2 + 4: test_ratchet.py reads it there) */
    "    cbz     r6, 3f\n"             /* length 0: a step boundary's call */
    "2:  bl      rt_fast\n"            /* 0 = the player as before, 1 = MOD, 2 = ratchets here */
    "    cmp     r0, #2\n"
    "    bne     1f\n"
    "    ldrd    r0, r1, [sp]\n"
    "    ldr     r3, [r1, #0x20]\n"    /* e */
    "    strd    r6, r3, [sp]\n"       /* b, e */
    "    mov     r2, r7\n"             /* the clock */
    "    mov     r3, r5\n"             /* a */
    "    bl      rt_play\n"
    "1:  add     sp, #8\n"
    "    pop     {r4, pc}\n"
    "3:  ldr     r2, [r0, #0x20]\n"    /* ... of step 0, the loop's start: a .seq may wait for it (seqfile.c) */
    "    cmp     r2, #0\n"
    "    mov     r2, r7\n"
    "    bne     2b\n"
    "    mov     r1, r7\n"             /* sf_wrap(the sequence, the clock, a, e) */
    "    mov     r2, r5\n"
    "    bl      sf_wrap\n"
    "    ldrd    r0, r1, [sp]\n"
    "    mov     r2, r7\n"
    "    ldr     r3, [r1, #0x20]\n"
    "    b       2b\n"
    "    .size rt_play_b2, . - rt_play_b2\n");

int rt_fast(uint8_t *seq, const int64_t *now);
int rt_play(uint8_t *seq, const int64_t *now, const void *clock, int32_t a, int32_t b, uint32_t e);

/* The playing pattern's step in ticks: FUN_0805cac0's result. Without a modulation slot on Step Len (its source list at
   seq + 0x2ac + 0x24 empty: FUN_0806fbd8 then returns 0, so the index is used as it is) that is round(table[index] x
   960) for the 15 entries of 0x080eca6c, read from this copy (test_ratchet.py checks every one against the call). */
#define SEQ_STEPMOD_SLOTS (0x2ac + 0x24)
static const uint16_t steps960[15] = {30720, 15360, 7680, 3840, 1920, 1280, 960, 640, 480, 320, 240, 160, 120, 80, 60};
static int64_t step_ticks(uint8_t *seq)
{
    uint32_t idx = *(const uint32_t *)(*(uint8_t *const *)(seq + SEQ_PAT) + PAT_STEPLEN);
    if (__builtin_expect(!*(const uint32_t *)(seq + SEQ_STEPMOD_SLOTS) && idx < 15, 1))
        return steps960[idx];
    int64_t s = 0;
    fw_step_ticks(&s, seq);
    return s;
}

/* an event's time as the player works it out (0x0805d240..0x0805d258): Step Mode floors it to its step */
static inline __attribute__((always_inline)) int64_t ev_time(int stepmode, const uint8_t *ev, uint32_t sl, int64_t base)
{
    uint32_t s = *(const uint32_t *)(ev + 4);
    if (stepmode)
        s = s / STEP_EVENT * sl;
    return (int64_t)(int32_t)s + base;
}

static inline __attribute__((always_inline)) const uint8_t *ev_at(const struct list *l, uint32_t i)
{
    return *l->pool + (l->h[i] & 0x3fffu) * EV_SIZE;
}

static unsigned hits_of(const uint8_t *ev, const uint8_t *pat)
{
    return ev[0] == 1 ? rt_hits(*(const uint32_t *)(ev + RT_FIELD), rt_step_1_64(*(const uint32_t *)(pat + PAT_STEPLEN))) : 1u;
}

/* Did the note just given to the player sound? Its PLAY byte: 0 or above 134 = no condition, it always does (the
   player's own test, 0x0805d39e..0x0805d3a8); else whether a note-on was posted to the app queue in the call (c0: its
   count before). */
static int sounded(unsigned cond, uint32_t e, uint32_t c0)
{
    if (cond == 0 || cond > 134)
        return 1;
    const uint8_t *q = (const uint8_t *)(e + Q_APP);
    uint32_t c1 = *(volatile const uint32_t *)(e + Q_APP + Q_COUNT);
    if (c1 > Q_SLOTS)
        c1 = Q_SLOTS;
    for (; c0 < c1; c0++) {
        unsigned t = q[c0 * Q_MSG];
        if (t == MSG_ON_PAD || t == MSG_ON_MIDI || t == MSG_ON_ALT)
            return 1;
    }
    return 0;
}

/* a mask of entry indices after entry i is dropped (the ones above move down one) */
static inline __attribute__((always_inline)) unsigned slot(const uint8_t *seq)
{
    uint32_t id = *(const uint32_t *)(seq + SEQ_ID);
    return (id & ~0x303u) == 0x10000u ? (id >> 6 | id) & 15u : RT_SLOTS - 1;
}

static void drop(struct rt *r, unsigned i)
{
    r->live &= ~(1u << i);
    r->of[r->hit[i].sl] &= ~(1u << i);
}

/* a .seq takes the sequence's place (seqfile.c, audio task): its pending hits go */
void rt_drop(uint8_t *seq)
{
    uint8_t *j = j3_block_b2();
    struct rt *r = (struct rt *)(j + J3_RTPLAY);
    for (uint32_t m = j ? r->of[slot(seq)] : 0; m; m &= m - 1)
        drop(r, (unsigned)__builtin_ctz(m));
}

/* the table full: drop the entries whose sequence did not play up to t0 (this block's start); -> the free entries */
static uint32_t purge(struct rt *r, int64_t t0)
{
    for (uint32_t m = r->live; m; m &= m - 1) {
        unsigned i = (unsigned)__builtin_ctz(m);
        if (r->hit[i].end < t0)
            drop(r, i);
    }
    return ~r->live & ((1u << RT_HITS) - 1u);
}

static int64_t hit_time(const struct rt_hit *x)
{
    return x->t1 + (int64_t)((x->k * x->span + x->n / 2u) / x->n);
}

/* the gate of one hit: the pattern's / n (2, 4, 8: exact in float, so L x this = (L / n) x the gate, bit for bit) */
static float part(float gate, unsigned n)
{
    return gate * (n == 2 ? 0.5f : n == 4 ? 0.25f : 0.125f);
}

static int room(uint32_t e)
{
    return *(volatile const uint32_t *)(e + Q_BCAST + Q_COUNT) < RT_QMAX
        && *(volatile const uint32_t *)(e + Q_APP + Q_COUNT) < RT_QMAX;
}

/* hit x->k of x, now: the player on a one-note copy of x's pattern */
static void play_hit(struct rt *r, struct rt_hit *x, int64_t t, uint8_t *seq, const void *clock, int32_t a, int32_t b,
                     uint32_t e)
{
    const uint32_t *src = (const uint32_t *)x->pat;
    for (unsigned w = 0; w < PAT_WORDS; w++)
        r->pat[w] = src[w];
    uint8_t *sp = (uint8_t *)r->pat;
    *(float *)(sp + PAT_GATE) = part(*(const float *)(x->pat + PAT_GATE), x->n);
    struct list *l = (struct list *)(sp + PAT_LIST);
    r->handle = 0;
    r->pool = (uint8_t *)r->ev;
    l->h = &r->handle;
    l->count = 1;
    l->index = 0;
    l->pool = &r->pool;
    *(int64_t *)(sp + PAT_BASE) = t;
    r->ev[0] = 1u | (uint32_t)x->chan << 16;           /* type 1, cond 0 (ALWAYS), channel */
    r->ev[1] = 0;                                       /* start: the loop start is the hit's time */
    r->ev[2] = x->len;
    r->ev[3] = 0;
    r->ev[4] = x->pitch | (uint32_t)x->vel << 16;
    r->ev[5] = 0;
    uint8_t **playing = (uint8_t **)(seq + SEQ_PAT), *keep = *playing;
    *playing = sp;
    fw_player(seq, clock, a, b, e);
    *playing = keep;
}

/* a ratcheted note (hits_of > 1 at any Step Len: 2, 4 or 8) */
static inline __attribute__((always_inline)) int ratcheted(const uint8_t *ev)
{
    uint32_t w = *(const uint32_t *)(ev + RT_FIELD);
    return (w == 2u || w == 4u || w == 8u) && ev[0] == 1;
}

/* Is a ratcheted note due in this call (the player would play it now)? The notes from the list's index on, while
   they are due (their time first: most calls stop at the first note, not due yet) */
static int due(uint8_t *seq, const uint8_t *pat, int64_t now)
{
    const struct list *l = (const struct list *)(pat + PAT_LIST);
    uint32_t i = l->index, n = l->count;
    if (i >= n)
        return 0;
    int stepmode = seq[SEQ_STEPMODE];
    uint32_t sl = stepmode ? (uint32_t)step_ticks(seq) : 0;
    int64_t base = *(const int64_t *)(pat + PAT_BASE);
    do {
        const uint8_t *ev = ev_at(l, i);
        if (ev_time(stepmode, ev, sl, base) >= now)
            return 0;
        if (ratcheted(ev))
            return 1;
    } while (++i < n);
    return 0;
}

/* due() from note i on, Step Len's ticks and the loop start given (rt_fast: a note before i was due) */
static __attribute__((noinline)) int due_next(const struct list *l, uint32_t i, uint32_t sl, int stepmode, int64_t base,
                                              int64_t now)
{
    for (; i < l->count; i++) {
        const uint8_t *ev = ev_at(l, i);
        if (ev_time(stepmode, ev, sl, base) >= now)
            return 0;
        if (ratcheted(ev))
            return 1;
    }
    return 0;
}

/* The merge: 0 = nothing of ours in this call after all (bank 1 calls the player) */
static __attribute__((noinline)) int merge(struct rt *r, uint8_t *seq, uint8_t *pat, int64_t now, const void *clock,
                                           int32_t a, int32_t b, uint32_t e)
{
    int64_t from = *(const int64_t *)((const uint8_t *)clock + CLOCK_POS) + a;
    int64_t base = *(const int64_t *)(pat + PAT_BASE);
    unsigned sl_ = slot(seq);
    uint32_t set = 0;                                   /* this sequence's entries that may play now (bit = index) */
    for (uint32_t m = r->of[sl_]; m; m &= m - 1) {
        unsigned i = (unsigned)__builtin_ctz(m);
        struct rt_hit *x = &r->hit[i];
        if (x->seq != seq)
            continue;                                   /* another id in the shared slot */
        if (x->end != from || x->pat != pat || base < x->base) {
            drop(r, i);                                 /* stopped, paused, moved, another pattern, or back */
            continue;
        }
        x->end = from + b;
        set |= 1u << i;
    }
    if (!set && !due(seq, pat, now))
        return 0;
    struct list *l = (struct list *)(pat + PAT_LIST);
    int64_t step = step_ticks(seq);
    uint32_t sl = (uint32_t)step;
    for (;;) {
        base = *(const int64_t *)(pat + PAT_BASE);
        uint32_t i = l->index, n = l->count;
        const uint8_t *ev = 0;
        int64_t te = 0;
        if (i < n) {
            ev = ev_at(l, i);
            te = ev_time(seq[SEQ_STEPMODE], ev, sl, base);
            if (te >= now)
                ev = 0;
        }
        struct rt_hit *h = 0;
        int64_t th = 0;
        unsigned hi = 0;
        if (set && !room(e))
            set = 0;                                    /* the queues only fill during a call: all of them wait */
        for (uint32_t m = set; m; m &= m - 1) {
            unsigned j = (unsigned)__builtin_ctz(m);
            struct rt_hit *x = &r->hit[j];
            int64_t t = hit_time(x);
            if (t < now && (!h || t < th || (t == th && x->ord < h->ord))) {
                h = x;
                th = t;
                hi = j;
            }
        }
        if (!ev && !h)
            break;
        if (ev && (!h || te <= th)) {                   /* the stock note first */
            unsigned hits = hits_of(ev, pat), cond = ev[1];
            uint32_t len = *(const uint32_t *)(ev + 8), span = seq[SEQ_STEPMODE] ? len / STEP_EVENT * sl : len;
            uint16_t chan = *(const uint16_t *)(ev + 2), pitch = *(const uint16_t *)(ev + 0x10), vel = *(const uint16_t *)(ev + 0x12);
            uint32_t free = ~r->live & ((1u << RT_HITS) - 1u);
            if (hits > 1 && span >= hits && !free)
                free = purge(r, *(const int64_t *)((const uint8_t *)clock + CLOCK_POS));
            int rat = hits > 1 && span >= hits && free;  /* else it plays as one plain note */
            uint32_t *gate = (uint32_t *)(pat + PAT_GATE), g = *gate;
            uint32_t c0 = *(volatile const uint32_t *)(e + Q_APP + Q_COUNT);
            if (rat) {                                  /* hit 1 is L / n long too */
                float f = part(*(const float *)gate, hits);
                *(float *)gate = f;
            }
            l->count = i + 1;                           /* the player stops after this one */
            fw_player(seq, clock, a, b, e);
            l->count = n;
            *gate = g;
            if (l->index != i + 1)
                break;                                  /* not taken (cannot happen: the same test as the player's) */
            if (rat && sounded(cond, e, c0)) {
                unsigned j = (unsigned)__builtin_ctz(free);
                set |= 1u << j;
                r->live |= 1u << j;
                r->of[sl_] |= 1u << j;
                struct rt_hit *x = &r->hit[j];
                x->ord = r->ord++;
                x->sl = (uint8_t)sl_;
                x->t1 = te;
                x->base = base;
                x->end = from + b;
                x->seq = seq;
                x->pat = pat;
                x->span = span;
                x->len = len;
                x->chan = chan;
                x->pitch = pitch;
                x->vel = vel;
                x->n = (uint8_t)hits;
                x->k = 1;
            }
        } else if (now - th > (int64_t)step) {
            drop(r, hi);                                /* more than one step late: a jump, or a long wait */
            set &= ~(1u << hi);
        } else {
            play_hit(r, h, th, seq, clock, a, b, e);
            if (++h->k >= h->n) {
                drop(r, hi);
                set &= ~(1u << hi);
            }
        }
    }
    return 1;
}

/* every block a sequence plays (bank 2 live): 0 = bank 1 calls the player as before, 1 = MOD (stepmod.h: recorded, not
   played), 2 = rt_play below (a ratchet pending or due in this call) */
int rt_fast(uint8_t *seq, const int64_t *now)
{
    uint8_t *j = j3_block_b2();
    if (!j)
        return 0;
    unsigned sl_ = slot(seq);
    if (sl_ < STEPMOD_SEQS && stepmod_play((struct stepmod *)(j + J3_STEPMOD), sl_, seq, now))
        return 1;
    const uint8_t *pat = *(uint8_t *const *)(seq + SEQ_PAT);
    if (!pat)
        return 0;
    const struct rt *r = (const struct rt *)(j + J3_RTPLAY);
    if (r->live && r->of[sl_])
        return 2;                                       /* this sequence's pending hits */
    /* due(), with Step Len's table read here: most calls end at the list's next note, not due yet (the player plays
       nothing in them); a note due costs a look at its word, and at the notes after it while they are due */
    const struct list *l = (const struct list *)(pat + PAT_LIST);
    uint32_t i = l->index;
    if (i >= l->count)
        return 0;
    const uint8_t *ev = ev_at(l, i);
    int stepmode = seq[SEQ_STEPMODE];
    uint32_t sl = 0;
    if (stepmode) {
        uint32_t idx = *(const uint32_t *)(pat + PAT_STEPLEN);
        if (*(const uint32_t *)(seq + SEQ_STEPMOD_SLOTS) || idx >= 15)
            return due(seq, pat, *now) ? 2 : 0;         /* Step Len modulated: FUN_0805cac0's step, in due() */
        sl = steps960[idx];
    }
    int64_t base = *(const int64_t *)(pat + PAT_BASE);
    if (ev_time(stepmode, ev, sl, base) >= *now)
        return 0;
    if (ratcheted(ev))
        return 2;
    return due_next(l, i + 1, sl, stepmode, base, *now) ? 2 : 0;
}

/* the merge's way in (rt_fast said 2) */
int rt_play(uint8_t *seq, const int64_t *now, const void *clock, int32_t a, int32_t b, uint32_t e)
{
    uint8_t *j = j3_block_b2();
    uint8_t *pat = *(uint8_t **)(seq + SEQ_PAT);
    if (!j || !pat)
        return 0;
    return merge((struct rt *)(j + J3_RTPLAY), seq, pat, *now, clock, a, b, e);
}
