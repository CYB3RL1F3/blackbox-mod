/* The pads' delays' memory (2.9): pdmem.h. Flash bank 2, leaf code, audio task only: no lock, no heap, no disk task. */
#include "padfx/pdmem.h"
#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")

#define RACK (*(uint8_t *const *)0x0806cd34u)     /* stock's effects object: two Repeaters, 0xd8 apart, busy flags at +0x638 */
#define REP_BYTES 0xd8u
#define REP_BUSY 0x638u
enum { SHUT, OPEN, IDLE, RISING };                /* pd_line.gate */

static const uint8_t rep_ptr[4] = {0x3c, 0x40, 0x4c, 0x50};   /* a Repeater's lines: 8 s left, right, 2 s left, right */
#define W32(p, o) (*(uint32_t *)((p) + (o)))

__attribute__((used, noinline)) struct pd_pool *pd_make(void) {
    uint8_t *rack = RACK;
    unsigned idle = rack[REP_BUSY + 1u] ? 0u : 1u;
    if (rack[REP_BUSY + idle])
        return 0;                                 /* both in use (a change of effect in its 256 frames): next block */
    uint8_t *r = rack + idle * REP_BYTES, *o = rack + (idle ^ 1u) * REP_BYTES;
    uint32_t base = W32(r, 0x3c), l1 = W32(r, 0x38) * 4u, l2 = W32(r, 0x48) * 4u;
    if (2u * (l1 + l2) != PD_BYTES || W32(r, 0x40) != base + l1 || W32(r, 0x4c) != base + 2u * l1 ||
        W32(r, 0x50) != base + 2u * l1 + l2 || (base & 31u) || base == W32(o, 0x3c))
        return 0;                                 /* not the memory this was written for: no pool */
    for (unsigned k = 0; k < 4u; k++)
        W32(r, rep_ptr[k]) = W32(o, rep_ptr[k]);
    struct pd_pool *p = (struct pd_pool *)base;
    for (uint32_t *z = (uint32_t *)base, *e = (uint32_t *)(p + 1); z < e; z++)
        *z = 0;
    p->chunks = (uint8_t *)base + PD_STATE_BYTES;
    p->nfree = PD_CHUNKS;
    for (unsigned k = 0; k < PD_CHUNKS; k++)
        p->c[k].next = (uint16_t)(k + 1u);        /* (the last one's is never followed: nfree says when to stop) */
    for (unsigned k = 0; k < PD_PADS; k++) {
        p->line[k].head = p->line[k].tail = p->line[k].mid = PD_NONE;
        p->line[k].frames = PD_BLOCK;
        p->line[k].gate = IDLE;
    }
    return p;
}

static int16_t *blk(struct pd_pool *p, unsigned c, uint32_t k) {
    return (int16_t *)(p->chunks + (c << (PD_CHUNK_LOG + 2u)) + (k << 9));
}

/* the first block that is still needed */
static uint32_t oldest(const struct pd_line *l) {
    return l->w - (l->frames + PD_BLOCK - 1u) / PD_BLOCK;
}

/* gives back the chunks nobody reads any more: they end two blocks at least before the oldest one needed (pd_time may fade that edge) */
static unsigned reclaim(struct pd_pool *p, struct pd_line *l) {
    uint32_t to = oldest(l) - 2u;
    unsigned first = l->head, i = first, last = PD_NONE, n = 0;
    while (i != PD_NONE && (int32_t)(to - p->c[i].at) >= (int32_t)PD_CHUNK_BLK)
        last = i, i = p->c[i].next, n++;
    if (n) {
        if (l->mid != PD_NONE && (int32_t)(to - p->c[l->mid].at) >= (int32_t)PD_CHUNK_BLK)
            l->mid = PD_NONE;
        l->from = p->c[last].at + PD_CHUNK_BLK;
        l->edge = (uint8_t)(p->c[last].ex >> 4u * (PD_CHUNK_BLK - 1u) != 0u);
        p->c[last].next = p->free;
        p->free = (uint16_t)first;
        p->nfree = (uint16_t)(p->nfree + n);
        l->held = (uint16_t)(l->held - n);
        l->head = (uint16_t)i;
        if (i == PD_NONE)
            l->tail = PD_NONE;
    }
    return n;
}

/* a stored block brought in from 0 or out to it, where a stretch could not be kept */
static void ramp(int16_t *s, int in) {
    for (int i = 0; i < (int)PD_BLOCK; i++) {
        int g = in ? i : (int)PD_BLOCK - i;
        s[2 * i] = (int16_t)(s[2 * i] * g / (int)PD_BLOCK);
        s[2 * i + 1] = (int16_t)(s[2 * i + 1] * g / (int)PD_BLOCK);
    }
}

__attribute__((used, noinline)) void pd_drop(struct pd_pool *p, unsigned pad) {
    struct pd_line *l = &p->line[pad];
    if (l->head != PD_NONE) {
        p->c[l->tail].next = p->free;
        p->free = l->head;
        p->nfree = (uint16_t)(p->nfree + l->held);
    }
    l->head = l->tail = l->mid = PD_NONE;
    l->held = 0;
    l->credit = l->hole = l->dying = l->edge = 0;
    l->from = l->w;
    p->tails &= (uint16_t)~(1u << pad);
}

__attribute__((used, noinline)) void pd_time(struct pd_pool *p, unsigned pad, uint32_t frames) {
    struct pd_line *l = &p->line[pad];
    l->frames = frames < PD_BLOCK ? PD_BLOCK : frames;
    if (l->edge && (int32_t)(l->from - oldest(l)) > 0) {   /* longer than what is kept: the sound starts there, faded in */
        if (l->head != PD_NONE && p->c[l->head].at == l->from)
            ramp(blk(p, l->head, 0), 1);
        l->edge = 0;
    }
    reclaim(p, l);
}

/* the tail that has had no new sound for longest is asked to end; one that nobody plays any more ends here */
static void ask(struct pd_pool *p) {
    unsigned best = PD_PADS;
    uint32_t most = PD_STILL - 1u;
    for (unsigned m = p->tails; m; m &= m - 1u) {
        unsigned k = (unsigned)__builtin_ctz(m);
        struct pd_line *l = &p->line[k];
        if (l->head == PD_NONE) {                 /* it has rung out since */
            p->tails &= (uint16_t)~(1u << k);
            continue;
        }
        if (l->dying) {
            if (++l->dying > 2u * PD_PADS)
                pd_drop(p, k);
            return;                               /* one at a time: its chunks are on their way */
        }
        if (l->idle > most)
            most = l->idle, best = k;
    }
    if (best != PD_PADS)
        p->line[best].dying = 1;
}

__attribute__((used, noinline)) unsigned pd_gate(struct pd_pool *p, unsigned pad, int sounds, int send) {
    struct pd_line *l = &p->line[pad];
    unsigned was = l->gate, end;
    l->idle++;
    if (send || l->head == PD_NONE)
        p->tails &= (uint16_t)~(1u << pad), l->dying = 0;
    else
        p->tails |= (uint16_t)(1u << pad);
    if (!sounds || !send) {
        l->gate = sounds ? RISING : IDLE;
        return sounds ? 1u : 3u;
    }
    if (p->nfree < PD_LOW + 2u * PD_CHUNK_BLK && p->tails)
        ask(p);
    if (p->nfree > PD_LOW)
        end = was != SHUT || p->nfree >= PD_LOW + PD_REOPEN;
    else {                                        /* only as much as it gives back: its oldest chunk is playing, or just has */
        int own = l->credit || (l->head != PD_NONE && (int32_t)(oldest(l) + PD_CHUNK_BLK - p->c[l->head].at) >= 0);
        end = was == OPEN ? own || (l->tail != PD_NONE && l->w - p->c[l->tail].at < PD_CHUNK_BLK - 1u) : was != SHUT && own;
    }
    if (end)
        l->idle = 0;
    else
        l->lost = PD_STILL;
    l->gate = end ? OPEN : SHUT;
    return end | (was == IDLE ? 2u : 0u);
}

__attribute__((used, noinline)) unsigned pd_read(struct pd_pool *p, unsigned pad, uint32_t delay, const int16_t **a,
                                                 unsigned *na, const int16_t **b, uint16_t *cur) {
    const struct pd_line *l = &p->line[pad];
    unsigned o = (0u - delay) & (PD_BLOCK - 1u), i = cur && *cur != PD_NONE ? *cur : l->head, ex = 0;
    uint32_t at = l->w - (delay + PD_BLOCK - 1u) / PD_BLOCK;
    const int16_t *s[2] = {p->zero, p->zero};
    if (i != PD_NONE)
        for (unsigned k = 0; k < (o ? 2u : 1u); k++, at++) {
            for (unsigned j; (j = p->c[i].next) != PD_NONE && (int32_t)(at - p->c[j].at) >= 0;)
                i = j;                            /* the last chunk that starts at `at` or before */
            if (cur && !k)
                *cur = (uint16_t)i;
            uint32_t n = at - p->c[i].at;
            if (n < PD_CHUNK_BLK && (p->c[i].ex >> 4u * n & 15u))
                s[k] = blk(p, i, n), ex |= (p->c[i].ex >> 4u * n & 15u) << 8u * k;
        }
    *a = s[0] + 2u * o;
    *na = PD_BLOCK - o;
    *b = s[1];
    return ex;
}

__attribute__((used, noinline)) int16_t *pd_write(struct pd_pool *p, unsigned pad) {
    const struct pd_line *l = &p->line[pad];
    if (l->tail != PD_NONE && l->w - p->c[l->tail].at < PD_CHUNK_BLK)
        return blk(p, l->tail, l->w - p->c[l->tail].at);
    return p->nfree ? blk(p, p->free, 0) : p->sink;   /* (taken in pd_wrote, if it sounds) */
}

__attribute__((used, noinline)) void pd_wrote(struct pd_pool *p, unsigned pad, unsigned ex) {
    struct pd_line *l = &p->line[pad];
    uint32_t w = l->w;
    if (ex) {
        struct pd_chunk *t = l->tail == PD_NONE ? 0 : &p->c[l->tail];
        if (!t || w - t->at >= PD_CHUNK_BLK) {
            if (!p->nfree) {                      /* not one left: this block of the loop is lost, its edges faded */
                p->holes++;
                if (!l->hole && t && w - t->at == PD_CHUNK_BLK && t->ex >> 4u * (PD_CHUNK_BLK - 1u) &&
                    l->frames >= 2u * PD_BLOCK)
                    ramp(blk(p, l->tail, PD_CHUNK_BLK - 1u), 0);
                l->hole = 1;
                l->lost = PD_STILL;
                goto done;
            }
            unsigned c = p->free;
            p->free = p->c[c].next;
            p->nfree--;
            if (t)
                t->next = (uint16_t)c;
            else
                l->head = (uint16_t)c;
            l->tail = (uint16_t)c;
            l->held++;
            t = &p->c[c];
            t->at = w;
            t->next = PD_NONE;
            t->ex = 0;
            if (l->credit)
                l->credit--;
        }
        t->ex |= ex << 4u * (w - t->at);
        if (l->hole)
            ramp(blk(p, l->tail, w - t->at), 1);
    }
    l->hole = 0;
done:
    l->w = w + 1u;
    unsigned n = reclaim(p, l);
    if (n) {
        n += l->credit;
        l->credit = (uint8_t)(n > 2u ? 2u : n);
        l->since = 0;
    } else if (l->credit && ++l->since > PD_CHUNK_BLK)
        l->credit = 0;
}
