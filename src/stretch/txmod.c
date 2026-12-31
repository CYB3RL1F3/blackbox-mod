/*
 * The slots on Texture's Grain Size and Scatter (2.12, txmod.h), as grain.c's on a Granular pad's settings. Original 1010music Blackbox,
 * firmware 3.1.9. Flash bank 2.
 *
 * A grain reads the two when it is born (stretch_dsp.c tx_ask) and keeps them: a source that moves changes the next one, so nothing
 * clicks, and nothing is worked out for a grain that sounds. A pad says it has a source by a Grain Size of 0 on the audio side
 * (clipspd.inc spd_want): one without pays that one look a grain. Per block, while a pad has one: the LFOs it reads are kept running, a
 * new list of slots is bound. The rows, their boxes, the CC that moves the knob: clipspd_ui.c, page2.c, ccvis.c, ccabs.c.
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
#define U32(p, o) (*(volatile uint32_t *)((uint8_t *)(uintptr_t)(p) + (o)))
#define I32(p, o) (*(volatile int32_t *)((uint8_t *)(uintptr_t)(p) + (o)))
#define F32(p, o) (*(volatile float *)((uint8_t *)(uintptr_t)(p) + (o)))
#define ENG_LAST_SEQ  0x12810u
#define PADS_VT       0x080d0890u
#define PAD_STEP      0x1390u
#define CELL_A        0xdc0u
#define SEGS          0x30u                /* a pad's segments, 0x70 bytes each */
#define LAYER         0x410u               /* its two layers (notes), from here on: */
#define L_LIST        0x328u               /* .. their segments, then how many */
#define L_VEL_        0x2acu               /* .. the note's own four (revmod.c rv_side) */
#define L_KEY_        0x2b4u
#define L_LFO1_       0x38cu
#define L_ENV_        0x4e0u

uint8_t *j3_block_b2(void);
uint8_t *master_block_b2(void);
const void *pf_global(const uint8_t *engine, const uint8_t *B, unsigned code);
const void *seqsrc_state(unsigned p, unsigned target, unsigned slot, unsigned code);       /* seqsrc.c (code 0: given back) */
void fxs_lfo_gone(const uint8_t *j3, struct lfo_state *ls, unsigned p, unsigned gone);

static const uint16_t ids[TXM_N] = {P_TXSIZE, P_TXSCAT};

void txm_init(struct pf *f)
{
    for (unsigned p = 0; p < 16u; p++)
        for (unsigned k = 0; k < TXM_N; k++) {
            struct pf_par *o = &f->tx.p[p].par[k];
            o->e[0].src = &f->tx.p[p].base[k];
            o->e[0].amt = 1.0f;
            o->n = 1;
            o->hi = 1.0f;
        }
}

/* ---- GUI ---- */
struct mslot { int32_t amount; uint16_t src, dest; int16_t slot; uint16_t _r; };
static float part(int v, int lo, int hi) { return (float)((v < lo ? lo : v > hi ? hi : v) - lo) / (float)(hi - lo); }

int txm_read(struct pf *f, uint8_t *j, unsigned p, const uint8_t *st, int on, int size, int scat)
{
    struct txm *r = &f->tx;
    struct txm_pad *d = &r->p[p];
    const unsigned bit = 1u << p;
    const struct mslot *m = *(const struct mslot *const *)(st + 0x10u);
    struct pf_mail t[3 * TXM_N];
    unsigned q = 0;
    uint32_t sig = 1;
    for (unsigned i = 0, n = m && on ? *(const volatile uint16_t *)(st + 0x14u) : 0u; i < n && i < 12u && q < 3u * TXM_N; i++) {
        const int k = txm_index(m[i].dest);
        if (k < 0 || (uint16_t)m[i].slot > 2u || !m[i].src ||
            (((m[i].src & 0x8000u) || (m[i].src | 1u) == 0x1du) && cca_moves(st, m[i].dest, m[i].src)))      /* (it moves the knob) */
            continue;
        t[q].code = m[i].src;
        t[q].k = (uint8_t)k;
        t[q].slot = (uint8_t)m[i].slot;
        t[q].amt = m[i].amount;
        sig = (sig ^ (uint32_t)m[i].amount ^ (uint32_t)m[i].src << 12 ^ (uint32_t)k << 28 ^ (uint32_t)m[i].slot << 9) * 0x01000193u;
        q++;
    }
    *(volatile float *)&d->base[TXM_SIZE].v = part(size, TX_SIZE_MIN, TX_SIZE_MAX);
    *(volatile float *)&d->base[TXM_SCAT].v = part(scat, 0, TX_SCAT_MAX);
    *(volatile uint16_t *)&r->used = (uint16_t)(q ? r->used | bit : r->used & ~bit);
    if (q)
        pf_open(j, PF_TXM);
    if (sig == d->sig || (!d->sig && !q)) {
        d->sig = sig;
        return q != 0;
    }
    if (__atomic_load_n(&r->req, __ATOMIC_ACQUIRE) & bit) {     /* the audio side has not taken the last one: next frame */
        f->seen[p].word = 0;
        return q != 0;
    }
    *(volatile uint8_t *)&d->nmail = PF_BUSY;
    __asm__ volatile("" ::: "memory");
    for (unsigned i = 0; i < q; i++)
        d->mail[i] = t[i];
    __asm__ volatile("" ::: "memory");
    *(volatile uint8_t *)&d->nmail = (uint8_t)q;
    d->sig = sig;
    __atomic_fetch_or(&r->req, bit, __ATOMIC_SEQ_CST);
    pf_open(j, PF_TXM);
    return q != 0;
}

/* ---- audio ---- */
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

enum { L_VEL, L_KEY, L_LFO, L_ENV };
static __attribute__((noinline)) void bind(const uint8_t *engine, const uint8_t *j, struct pf *f, uint8_t *B, unsigned p)
{
    struct txm *r = &f->tx;
    struct txm_pad *d = &r->p[p];
    const unsigned nmail = d->nmail > 3u * TXM_N ? 0u : d->nmail, had = r->lfos >> (p * 2u) & 3u;
    unsigned mods = 0, note = 0, lfos = 0, seqs = 0;
    uint8_t *m = master_block_b2();
    struct lfo_state *ls = m ? (struct lfo_state *)(m + LFO_OFFSET) : 0;
    d->part = B[0x29] ? 1u : 2u;
    for (unsigned k = 0; k < TXM_N; k++)
        d->par[k].e[1].src = d->par[k].e[2].src = d->par[k].e[3].src = 0;
    for (unsigned i = 0; i < nmail; i++)
        if (STEPMOD_IS_SRC(d->mail[i].code))
            seqs |= 1u << (d->mail[i].k * 3u + d->mail[i].slot);
    for (unsigned gone = d->seqs & ~seqs; gone; gone &= gone - 1u) {
        const unsigned at = (unsigned)__builtin_ctz(gone);
        seqsrc_state(p, ids[at >= 3u], at >= 3u ? at - 3u : at, 0);
    }
    d->seqs = (uint8_t)seqs;
    for (unsigned i = 0; i < nmail; i++) {
        const struct pf_mail *t = &d->mail[i];
        const unsigned code = t->code;
        const void *src;
        if (LR_IS_SRC(code)) {                       /* below, once the others are in place */
            mods |= 1u << t->k;
            continue;
        }
        if (code == 0x0du || code == 0x0eu || code == 4u || code == 1u) {
            src = &d->lat[code == 0x0du ? L_VEL : code == 0x0eu ? L_KEY : code == 4u ? L_LFO : L_ENV];
            note |= 1u << t->k;
        } else if (code == 5u || code == 6u) {
            src = ls ? &ls->l[p][code - 5u] : 0;
            lfos |= src ? 1u << (code - 5u) : 0u;
        } else if (!(src = pf_global(engine, B, code)))
            src = seqsrc_state(p, ids[t->k], t->slot, code);
        if (!src)
            continue;
        d->par[t->k].e[t->slot + 1u].src = src;
        d->par[t->k].e[t->slot + 1u].amt = (float)t->amt * 0.001f;
        mods |= 1u << t->k;
    }
    for (unsigned k = 0; k < TXM_N; k++) {
        struct pf_par *o = &d->par[k];
        unsigned n = 0;
        for (unsigned s = 0; s < 4u; s++)
            if (o->e[s].src)
                o->ord[n++] = (uint8_t)s;
        o->n = n;
    }
    d->mods = (uint8_t)mods;
    d->note = (uint8_t)note;
    r->lfos = (r->lfos & ~(3u << (p * 2u))) | lfos << (p * 2u);
    f->lent = f->rv.lfos | f->gr.lfos | r->lfos;     /* (padfx.c lfos_whose) */
    if ((had & ~lfos) && ls)                         /* LFO 2 / 3 no longer read here: worked out no more */
        fxs_lfo_gone(j, ls, p, had & ~lfos);
    for (unsigned i = 0; i < nmail; i++) {
        const struct pf_mail *t = &d->mail[i];
        if (!LR_IS_SRC(t->code))
            continue;
        uint8_t *P = B[0x29] ? B : B + CELL_A;       /* the slot's setup, as the control tick would hand it over */
        struct { uint32_t type, z4, id, target, slot; uint16_t code; int16_t amt; } c =
            {0x3a, 0, U32(P, 0x18u), ids[t->k], t->slot, t->code, (int16_t)t->amt};
        lr_setup_pad(P, (uint8_t *)&c, 1);
        lr_setup_end();
    }
}

void txm_lfos(const struct pf *f)
{
    uint8_t *m = f->tx.lfos ? master_block_b2() : 0;
    if (m)
        ((struct lfo_state *)(m + LFO_OFFSET))->active |= f->tx.lfos;
}

int txm_block(const uint8_t *engine, struct pf *f)
{
    struct txm *r = &f->tx;
    const unsigned req = __atomic_load_n(&r->req, __ATOMIC_ACQUIRE);
    uint8_t *P0 = pad0_of(engine), *j = j3_block_b2();
    for (unsigned go = P0 && j ? *(const volatile uint16_t *)&r->used | req : 0u; go; go &= go - 1u) {
        const unsigned p = (unsigned)__builtin_ctz(go), bit = 1u << p;
        uint8_t *B = P0 + ((p & 3u) * 4u + (p >> 2)) * PAD_STEP;
        struct txm_pad *d = &r->p[p];
        if ((req & bit) || (d->part && d->part != (B[0x29] ? 1u : 2u) && !(d->nmail & PF_BUSY))) {     /* new slots, or the pad plays with its
                                                                                                           other part */
            bind(engine, j, f, B, p);
            __atomic_fetch_and(&r->req, (uint16_t)~bit, __ATOMIC_SEQ_CST);
        }
    }
    return *(const volatile uint16_t *)&r->used | *(const volatile uint16_t *)&r->req;
}

static float value(const struct txm_pad *d, unsigned k)
{
    const struct pf_par *o = &d->par[k];
    float x = o->e[0].src ? ((const struct pf_src *)o->e[0].src)->v : 0.0f;     /* (0 while a take plays: liverec_eng.c has it) */
    if (d->mods >> k & 1u)
        for (unsigned s = 1; s < 4u; s++)
            if (o->e[s].src)
                x += o->e[s].amt * ((const struct pf_src *)o->e[s].src)->v;
    return x > 0.0f ? x < 1.0f ? x : 1.0f : 0.0f;
}

void txm_now(unsigned p, const uint8_t *B, const uint8_t *seg, uint16_t *ms, uint16_t *scat)
{
    const uint8_t *j = j3_block_b2();
    struct pf *f = j ? pf_state(j) : 0;
    if (!f) {
        *ms = TX_SIZE;
        *scat = TX_SCAT;
        return;
    }
    struct txm_pad *d = &f->tx.p[p];
    if (d->note) {
        const int32_t si = (int32_t)((uint32_t)(seg - B) - SEGS) / 0x70;
        const uint8_t *l = B;                        /* its note's layer: the second if the segment is in that one's list */
        for (int i = 0, n = I32(B, LAYER + L_LIST + 0x10u); i < n && i < 4; i++)
            if (I32(B, LAYER + L_LIST + 4u * (unsigned)i) == si)
                l = B + LAYER;
        d->lat[L_VEL].v = F32(l, L_VEL_);
        d->lat[L_KEY].v = F32(l, L_KEY_);
        d->lat[L_LFO].v = F32(l, L_LFO1_);
        d->lat[L_ENV].v = F32(l, L_ENV_);
    }
    *ms = (uint16_t)(TX_SIZE_MIN + (int)(value(d, TXM_SIZE) * (float)(TX_SIZE_MAX - TX_SIZE_MIN) + 0.5f));
    *scat = (uint16_t)(int)(value(d, TXM_SCAT) * (float)TX_SCAT_MAX + 0.5f);
}
