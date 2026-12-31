/*
 * EUCLID sequences (CYBER2.6), bank 2: the rhythm engine and the editor's core. The rings' pixels are the renderer's
 * (euclid.h: eu_palette, eu_draw, eu_hit).
 *
 * What it is: a PADS sequence (mode 0xb7 = 0) whose layer-0 store holds setting 0x195 ("euclid", bank 1: name.c
 * registers it 0..2, padcolour.c seq_defaults adds it to every sequence store, j3_xml.c leaves its default 0 out of
 * preset.xml). 1 = EUCLID with the other rings' guide circles, 2 = without them. Playback, recording, UNDO, the
 * clipboard, the grid and saving are stock PADS: the flag is never read by anything that plays.
 *
 * The mode list (the piano roll's header button, 0xb7): PADS, KEYS, EUCLID, MOD in stock's 4-entry column, MIDI to its
 * right on the first row. The registry keeps stepmod.c's four names (the Seq tab and the header label read it by
 * value); only the popup the header button opens gets five (the view's notify slot, eu_notify: stock fills it from the
 * registry, which holds the column's four names for that one call, so the column is stock's 4-entry layout; the fifth
 * button is then added with the calls of stock's fill loop), its highlight from (mode, flag), and a pick is handed on as
 * stock's set of 0xb7 with the mode (EUCLID = PADS). The
 * flag: written at once when the cell is PADS already; after the mode change when the class changes (KEYS / MIDI /
 * MOD -> EUCLID: the next frames, once the cell reads PADS, so stock's UNDO backup of the switch holds the old cell).
 * Leaving EUCLID for KEYS / MIDI / MOD: the send of the new mode to the engine (seqfix.c sm_mode -> stepmod.c
 * sm_mode_b2 -> eu_mode_sent) clears a flag left on a cell that is no longer PADS, after the switch's backup.
 *
 * The screen (the piano roll, shown sequence EUCLID): header "EUCLID" (its button 1 px wider, Edit 1 px narrower on
 * its left, both back when the shown sequence is not EUCLID), Event hidden as on MOD, EDIT's "Fold Scale" (a roll
 * display option, nothing to fold here) reads "Circle On" / "Circle Off" and toggles 1 <-> 2. Knobs: TL pad 1..16,
 * TR type, BL rotate the ring, BR the step cursor. Touch: a dot toggles its step (that ring current, the cursor on it);
 * the panel's "Step N" line toggles the cursor's step. Every edit is ordinary PADS events (a roll tap's event: type 1,
 * pad in byte 2 | 0x100, length one step, pitch 0, velocity 0, id from the app's counter), the engine gets each changed
 * event at once, one post per event as stock's roll edits send them (a playing sequence plays on: no restart, no cut;
 * 2.6), the project is marked changed. The first TR / BL detent of a run on a ring snapshots
 * the cell into the grid's UNDO buffer (FUN_08098254). All or nothing at the layer's 511 events ("FULL").
 * The roll is redrawn only when something it shows changed (playhead step, the layer's events, cursor, pad, option):
 * stock's view tick asks for a full roll every frame (FUN_080c17e0 @0x080c183e), which the EUCLID tick drops. A change
 * asks for both passes: the full one (dirty[0]) draws the bottom LTDC layer, the partial one (dirty[1]) the top layer
 * (FUN_0808b2d0: FUN_0808f7e8(surface, 0 / 1)), and the box is opaque on both. The partial pass also runs whenever stock
 * asks for it (a moving playhead: FUN_080ba420 sets roll + 0xa939 every frame the transport runs), so with the
 * full pass alone a stopped transport left the top layer's last box over the new one.
 *
 * Ratchets (2.6, ratchet.h): the rewrite and the rotation keep every field of the events they keep, so a step that stays
 * on keeps its hits; the current ring's ratcheted steps are marked on their dots (the scene's rt_hit); an event's hit
 * word is part of the redraw signature. Editing them is the PADS roll's (stepmod.c).
 *
 * Steps are 0-based here (UI step 1 = bit 0).
 */
#include <stdint.h>
#include "seqs/euclid.h"
#include "core/j3.h"
#include "name/name.h"
#include "seqs/ratchet.h"
#include "files/saveload.h"
#include "stepmod/stepmod.h"

#define FN(addr) ((addr) | 1u)

/* ======================================================================== the rhythm engine (CYBER2.6 research, proved:
   every E(k, n) n <= 256, the lists, detection, the detent; test_euclid.py repeats the cross checks against the model
   host/euclid_model.py). Leaf code: no library calls, no memset / memcpy, no floats, no recursion. */

#define EU_W       (EU_MAXN / 32u)
#define EU_LV      16

typedef struct { uint32_t w[EU_W]; } eu_row;

static void eu_zero(eu_row *b)
{
    for (unsigned i = 0; i < EU_W; i++)
        b->w[i] = 0;
}
static inline void eu_set(eu_row *b, unsigned i) { b->w[i >> 5] |= 1u << (i & 31u); }
static inline unsigned eu_get(const eu_row *b, unsigned i) { return b->w[i >> 5] >> (i & 31u) & 1u; }

unsigned eu_pop(const eu_row *b)
{
    unsigned c = 0;
    for (unsigned i = 0; i < EU_W; i++)
        for (uint32_t v = b->w[i]; v; v &= v - 1)
            c++;
    return c;
}

static int eu_eq(const eu_row *a, const eu_row *b)
{
    for (unsigned i = 0; i < EU_W; i++)
        if (a->w[i] != b->w[i])
            return 0;
    return 1;
}

/* every hit moves r steps later (r may be negative), wrapping inside n */
void eu_rot(const eu_row *s, unsigned n, int r, eu_row *d)
{
    int m = r % (int)n;
    unsigned off = (unsigned)(m < 0 ? m + (int)n : m);
    eu_zero(d);
    for (unsigned i = 0, j = off; i < n; i++, j = j + 1 == n ? 0 : j + 1)
        if (eu_get(s, i))
            eu_set(d, j);
}

/* E(k, n): Bjorklund's recursive form (counts / remainders, then build), rotated so step 1 is a hit. k = 0: empty. */
void eu_euclid(unsigned k, unsigned n, eu_row *out)
{
    uint16_t cnt[EU_LV + 1], rem[EU_LV + 2];
    struct { int8_t lv; uint16_t i; } st[EU_LV + 4];
    eu_row raw;
    eu_zero(out);
    if (!k || k > n || n > EU_MAXN)
        return;
    unsigned divisor = n - k, lv = 0;
    rem[0] = (uint16_t)k;
    for (;;) {
        cnt[lv] = (uint16_t)(divisor / rem[lv]);
        rem[lv + 1] = (uint16_t)(divisor % rem[lv]);
        divisor = rem[lv];
        lv++;
        if (rem[lv] <= 1 || lv >= EU_LV)
            break;
    }
    cnt[lv] = (uint16_t)divisor;
    /* build(l): build(l - 1) cnt[l] times, then build(l - 2) if rem[l]; build(-1) = a rest, build(-2) = a hit */
    eu_zero(&raw);
    unsigned pos = 0, sp = 0;
    st[0].lv = (int8_t)lv;
    st[0].i = 0;
    for (;;) {
        int l = st[sp].lv;
        if (l < 0) {
            if (l == -2 && pos < n)
                eu_set(&raw, pos);
            pos++;
        } else if (st[sp].i < cnt[l]) {
            st[sp].i++;
            sp++;
            st[sp].lv = (int8_t)(l - 1);
            st[sp].i = 0;
            continue;
        } else if (st[sp].i == cnt[l] && rem[l]) {
            st[sp].i++;
            sp++;
            st[sp].lv = (int8_t)(l - 2);
            st[sp].i = 0;
            continue;
        }
        if (!sp)
            break;
        sp--;
    }
    unsigned f = 0;
    while (f < n && !eu_get(&raw, f))
        f++;
    eu_rot(&raw, n, -(int)f, out);
}

/* Named rhythms: native length m (<= 32), its hits (bit 0 = step 1), the label (Toussaint 2005). The only table to
   change for another list (host/euclid_model.py NAMED writes it). */
struct eu_named { char label[11]; uint8_t m; uint32_t bits; };
#include "seqs/euclid_named.inc"
#define EU_NAMED ((unsigned)(sizeof eu_named / sizeof eu_named[0]))

/* the named rhythm laid on n steps by angle (m divides n); 0 when it does not fit */
static int eu_named_on(unsigned j, unsigned n, eu_row *out)
{
    unsigned m = eu_named[j].m;
    eu_zero(out);
    if (!m || n % m)
        return 0;
    for (unsigned i = 0; i < m; i++)
        if (eu_named[j].bits >> i & 1u)
            eu_set(out, i * (n / m));
    return 1;
}

static int eu_necklace(const eu_row *a, const eu_row *b, unsigned n)
{
    eu_row t;
    if (eu_pop(a) != eu_pop(b))
        return 0;
    for (unsigned r = 0; r < n; r++) {
        if (!eu_get(b, r))
            continue;                   /* a's step 1 (always a hit here) must land on a hit of b */
        eu_rot(a, n, (int)r, &t);
        if (eu_eq(&t, b))
            return 1;
    }
    return 0;
}

struct eu_entry {
    uint16_t k;                         /* hits */
    int16_t named;                      /* -1 plain E(k, n); else the named rhythm shown alone */
    int16_t label;                      /* plain: the first named rhythm merged into it (its name shown), or -1 */
    eu_row bits;                        /* rotation 0 */
};

/* the list for one n: OFF, then for each k E(k, n) and the named rhythms with k hits that fit n */
#define EU_OUT    0u                    /* named rhythm j does not fit n, or is a rotation of an earlier entry */
#define EU_ALONE  1u                    /* its own entry, after E(k, n) */
#define EU_MERGED 2u                    /* a rotation of E(k, n): names that entry */
struct eu_list_n { uint16_t n, count; uint8_t st[EU_NAMED], k[EU_NAMED]; };

void eu_list_build(unsigned n, struct eu_list_n *L)
{
    eu_row b, e, o;
    L->n = (uint16_t)n;
    L->count = (uint16_t)(1u + n);
    for (unsigned j = 0; j < EU_NAMED; j++) {
        L->st[j] = EU_OUT;
        L->k[j] = 0;
        if (!eu_named_on(j, n, &b))
            continue;
        unsigned k = eu_pop(&b);
        L->k[j] = (uint8_t)k;
        eu_euclid(k, n, &e);
        if (eu_necklace(&b, &e, n)) {
            L->st[j] = EU_MERGED;
            continue;
        }
        unsigned dup = 0;
        for (unsigned i = 0; i < j && !dup; i++)
            if (L->st[i] == EU_ALONE && L->k[i] == k && eu_named_on(i, n, &o) && eu_necklace(&o, &b, n))
                dup = 1;
        if (!dup) {
            L->st[j] = EU_ALONE;
            L->count++;
        }
    }
}

/* index of the plain entry E(k, n) (k >= 1) */
static unsigned eu_plain_at(const struct eu_list_n *L, unsigned k)
{
    unsigned at = k;
    for (unsigned j = 0; j < EU_NAMED; j++)
        at += L->st[j] == EU_ALONE && L->k[j] < k;
    return at;
}

/* entry idx (0 = OFF); 0 when out of range */
int eu_entry(const struct eu_list_n *L, unsigned idx, struct eu_entry *e)
{
    unsigned n = L->n;
    if (!n || n > EU_MAXN || idx >= L->count)
        return 0;
    e->named = -1, e->label = -1;
    if (idx == 0) {
        e->k = 0;
        eu_zero(&e->bits);
        return 1;
    }
    unsigned k = 1, at = 1;
    for (;;) {
        unsigned run = 1;
        for (unsigned j = 0; j < EU_NAMED; j++)
            run += L->st[j] == EU_ALONE && L->k[j] == k;
        if (idx < at + run)
            break;
        at += run;
        k++;
    }
    e->k = (uint16_t)k;
    if (idx == at) {
        eu_euclid(k, n, &e->bits);
        for (unsigned j = 0; j < EU_NAMED; j++)
            if (L->st[j] == EU_MERGED && L->k[j] == k) {
                e->label = (int16_t)j;
                eu_named_on(j, n, &e->bits);    /* the entry takes the rhythm's notated phase */
                break;
            }
        return 1;
    }
    for (unsigned j = 0; j < EU_NAMED; j++)
        if (L->st[j] == EU_ALONE && L->k[j] == k && ++at == idx) {
            e->named = (int16_t)j;
            eu_named_on(j, n, &e->bits);
            return 1;
        }
    return 0;
}

/* the row's type: 1 and (*idx, *rot) when the row is an entry turned by rot (the hint first: symmetric patterns);
   0 = CUSTOM. Only the entries with the row's hit count are tried. */
int eu_detect(const struct eu_list_n *L, const eu_row *row, int hint, unsigned *idx, unsigned *rot)
{
    struct eu_entry e;
    eu_row t;
    unsigned n = L->n, h = eu_pop(row);
    unsigned first = h ? eu_plain_at(L, h) : 0u;
    for (unsigned i = first; i < L->count; i++) {
        if (!eu_entry(L, i, &e) || e.k != h)
            break;
        if (hint >= 0) {
            eu_rot(&e.bits, n, hint, &t);
            if (eu_eq(&t, row)) {
                *idx = i, *rot = (unsigned)hint % n;
                return 1;
            }
        }
        for (unsigned r = 0; r < n; r++) {
            if (h && !eu_get(row, r))
                continue;               /* the entry's step 1 (a hit) must land on a hit of the row */
            eu_rot(&e.bits, n, (int)r, &t);
            if (eu_eq(&t, row)) {
                *idx = i, *rot = r;
                return 1;
            }
        }
    }
    return 0;
}

/* CUSTOM row, first top-right detent: E(h, n) (h = its hits, at least 1) at the rotation keeping the most steps */
void eu_snap(const struct eu_list_n *L, const eu_row *row, unsigned *idx, unsigned *rot)
{
    struct eu_entry e;
    eu_row t;
    unsigned n = L->n, h = eu_pop(row), best = 0, keep = 0;
    if (!h)
        h = 1;
    *idx = eu_plain_at(L, h);
    eu_entry(L, *idx, &e);
    for (unsigned r = 0; r < n; r++) {
        eu_rot(&e.bits, n, (int)r, &t);
        unsigned c = 0;
        for (unsigned w = 0; w < EU_W; w++)
            for (uint32_t v = t.w[w] & row->w[w]; v; v &= v - 1)
                c++;
        if (c > keep || r == 0)
            keep = c, best = r;
    }
    *rot = best;
}

/* one top-right detent (d = +1 / -1), clamped at both ends: the new row, its entry and rotation */
void eu_turn(const struct eu_list_n *L, const eu_row *row, int d, int hint, eu_row *out, unsigned *idx, unsigned *rot)
{
    struct eu_entry e;
    unsigned i, r;
    if (!eu_detect(L, row, hint, &i, &r)) {
        eu_snap(L, row, &i, &r);
    } else {
        int j = (int)i + d, last = (int)L->count - 1;
        i = (unsigned)(j < 0 ? 0 : j > last ? last : j);
    }
    eu_entry(L, i, &e);
    eu_rot(&e.bits, L->n, (int)r, out);
    *idx = i, *rot = r;
}

/* ---- stock PADS events (the app's pattern list) ---- */

struct eu_event {                       /* 0x18 bytes */
    uint8_t type, cond;
    uint16_t sub;                       /* PADS: 0x100 | pad (the roll keeps type 1, byte 3 bit 0, pitch 0) */
    uint32_t start, length, id;
    uint16_t pitch, velocity;
    uint32_t x14;
};
struct eu_list {                        /* a layer + 0x18: handles sorted by start, low 14 bits index the pool */
    uint16_t *handles;
    uint32_t count, index, _r;
    struct eu_event **pool;
};
typedef void (*eu_set_fn)(struct eu_list *l, const struct eu_event *e);
typedef void (*eu_del_fn)(struct eu_list *l, uint32_t id);
#define fw_list_set ((eu_set_fn)FN(0x08063b38))   /* add / update by id; refused when count + 1 > 511 */
#define fw_list_del ((eu_del_fn)FN(0x08063c08))   /* by id: id 0 deletes EVERY event of the list */
#define EU_EVENTS  511u

static struct eu_event *ev_at(const struct eu_list *l, unsigned i)
{
    return *l->pool + (l->handles[i] & 0x3fffu);
}

/* The engine's copy of the edited layer, one event at a time, as stock's own roll edits send it: an add / a move is
   FUN_0804c798 (kind 1: add, or update by id; the roll's add FUN_08097f1c @0x080980ca), a removal FUN_0804c7e8 (kind 2,
   by id; the roll's delete @0x0809817c), each with the cell's engine id and the layer. Nothing else goes: the send of
   the whole layer (FUN_080985a0) posts every layer-0 setting again, and the engine's handlers of 0xb7 / 0xbe / 0xc0
   (its setting switch @0x0805ebda) restart the playing sequence. The engine applies each post with the app's own list
   calls (seqfix.c seq_set / seq_del), in the order the app made them, so its copy stays the app's list, order included. */
struct eu_to { uint32_t cell, layer; };            /* the cell's engine id (0x10000 | row << 8 | col), the layer */
typedef void (*evset_fn)(uint32_t eng, uint32_t cell, const struct eu_event *e, uint32_t x, uint32_t layer);
typedef void (*evdel_fn)(uint32_t eng, uint32_t cell, uint32_t id, uint32_t layer);
#define fw_ev_set  ((evset_fn)FN(0x0804c798))
#define fw_ev_del  ((evdel_fn)FN(0x0804c7e8))      /* id 0 empties the engine's layer: never posted */
#define EU_ENG     0x2400a9c0u                      /* the engine object stock passes (FUN_080985a0's literal) */
#define EU_APP_X   (*(const volatile uint32_t *)(0x24020088u + 0x8cbcu))   /* the app word stock passes with an event */

static void to_set(const struct eu_to *to, const struct eu_event *e)
{
    if (to)
        fw_ev_set(EU_ENG, to->cell, e, EU_APP_X, to->layer);
}

static void to_del(const struct eu_to *to, uint32_t id)
{
    if (to && id)
        fw_ev_del(EU_ENG, to->cell, id, to->layer);
}

/* the pad an event lights, as the PADS roll reads it (FUN_080bfeec: (word & 0x010000ff) == 0x01000001, pitch 0, the
   row = byte 2); 0xff: none */
static unsigned ev_pad(const struct eu_event *e)
{
    return e->type == 1 && (e->sub & 0x100u) && !e->pitch && (e->sub & 0xffu) < 16u ? (e->sub & 0xffu) : 0xffu;
}

/* the pad's steps: an event of the pad starting in step s lights dot s; events past the loop light nothing */
void eu_row_of(const struct eu_list *l, unsigned pad, unsigned unit, unsigned n, eu_row *out)
{
    uint32_t loop = unit * n;
    eu_zero(out);
    for (unsigned i = 0; i < l->count; i++) {
        const struct eu_event *e = ev_at(l, i);
        if (ev_pad(e) == pad && e->start < loop)
            eu_set(out, e->start / unit);
    }
}

/* every pad's steps in one walk of the list: rows[p] for pad p < 16 */
static void eu_rows_all(const struct eu_list *l, unsigned unit, unsigned n, struct eu_ring *rings)
{
    uint32_t loop = unit * n;
    for (unsigned p = 0; p < 16; p++)
        for (unsigned w = 0; w < EU_W; w++)
            rings[p].hit[w] = 0;
    for (unsigned i = 0; i < l->count; i++) {
        const struct eu_event *e = ev_at(l, i);
        unsigned p = ev_pad(e), s;
        if (p < 16 && e->start < loop) {
            s = e->start / unit;
            rings[p].hit[s >> 5] |= 1u << (s & 31u);
        }
    }
}

/* the type rewrite. Steps in `want` keep every event they have, untouched; the pad's other steps (inside the loop)
   lose theirs; steps of `want` with none get a roll tap's event. All or nothing: 0 = refused, nothing changed.
   to: each removal and add also goes to the engine's copy (0 = none). */
int eu_write_row(struct eu_list *l, unsigned pad, unsigned unit, unsigned n, const eu_row *want, uint32_t *ids,
                 const struct eu_to *to)
{
    eu_row have;
    uint32_t loop = unit * n;
    unsigned drop = 0, add = 0;
    eu_row_of(l, pad, unit, n, &have);
    for (unsigned i = 0; i < l->count; i++) {
        const struct eu_event *e = ev_at(l, i);
        if (ev_pad(e) == pad && e->start < loop && !eu_get(want, e->start / unit))
            drop++;
    }
    for (unsigned s = 0; s < n; s++)
        add += eu_get(want, s) && !eu_get(&have, s);
    if (l->count - drop + add > EU_EVENTS)
        return 0;
    for (unsigned i = l->count; i-- > 0;) {        /* from the end: a delete only moves the handles after it */
        const struct eu_event *e = ev_at(l, i);
        if (ev_pad(e) == pad && e->start < loop && !eu_get(want, e->start / unit) && e->id) {
            uint32_t id = e->id;
            fw_list_del(l, id);                    /* never id 0: that clears the list */
            to_del(to, id);
        }
    }
    for (unsigned s = 0; s < n; s++)
        if (eu_get(want, s) && !eu_get(&have, s)) {
            struct eu_event e;
            e.type = 1, e.cond = 0, e.sub = (uint16_t)(0x100u | pad);
            e.start = s * unit, e.length = unit, e.id = (*ids)++;
            e.pitch = 0, e.velocity = 0, e.x14 = 0;
            fw_list_set(l, &e);                    /* a fresh id: an add */
            to_set(to, &e);
        }
    return 1;
}

/* bottom-left detent: the pad's events inside the loop move d steps, wrapping; every other field kept. Each moved
   handle is taken out and put back after the events already at its new start (stock's insert rule), in list order.
   to: each moved event also goes to the engine's copy, in that order (an update by id there: out, then in after the
   events at its new start, which gives the same order). 1 = the engine's copy follows (or nothing moved); 0 = a moved
   event has id 0 (an update by id 0 empties the engine's layer), nothing was posted: the caller sends the layer. */
int eu_rotate_row(struct eu_list *l, unsigned pad, unsigned unit, unsigned n, int d, const struct eu_to *to)
{
    uint32_t loop = unit * n;
    int m = d % (int)n;
    uint32_t shift = (uint32_t)(m < 0 ? m + (int)n : m) * unit;
    if (!shift || !l->count)
        return 1;
    unsigned moved = 0, cnt = l->count, zero = 0;
    for (unsigned i = 0; i < cnt; i++) {
        const struct eu_event *e = ev_at(l, i);
        if (ev_pad(e) == pad && e->start < loop) {
            moved++;
            zero |= !e->id;
        }
    }
    if (!moved)
        return 1;
    if (zero)
        to = 0;
    for (unsigned done = 0, i = 0; done < moved; ) {   /* the pad's handles to the back, in their order */
        const struct eu_event *e = ev_at(l, i);
        if (ev_pad(e) == pad && e->start < loop && i < cnt - done) {
            uint16_t h = l->handles[i];
            for (unsigned j = i; j + 1 < cnt; j++)
                l->handles[j] = l->handles[j + 1];
            l->handles[cnt - 1] = h;
            done++;
            continue;
        }
        i++;
    }
    for (unsigned k = 0; k < moved; k++) {         /* each one at its new start, after the equal ones */
        unsigned at = cnt - moved + k;
        uint16_t h = l->handles[at];
        struct eu_event *e = *l->pool + (h & 0x3fffu);
        uint32_t s = e->start + shift;
        e->start = s >= loop ? s - loop : s;
        unsigned j = at;
        while (j && ev_at(l, j - 1)->start > e->start) {
            l->handles[j] = l->handles[j - 1];
            j--;
        }
        l->handles[j] = h;
        to_set(to, e);
    }
    return to != 0;
}

/* a dot: off -> on (a tap's event), on -> off (every event of the pad in that step) */
int eu_toggle(struct eu_list *l, unsigned pad, unsigned unit, unsigned n, unsigned step, uint32_t *ids,
              const struct eu_to *to)
{
    eu_row have;
    if (step >= n)
        return 0;
    eu_row_of(l, pad, unit, n, &have);
    have.w[step >> 5] ^= 1u << (step & 31u);
    return eu_write_row(l, pad, unit, n, &have, ids, to);
}

/* ======================================================================== the editor */

typedef uint8_t *(*cell_fn)(uint8_t *app, const void *ref, unsigned layer);
typedef uint8_t *(*pad_store_fn)(uint8_t *app, const void *ref);
typedef uint32_t (*get_fn)(const void *store, unsigned id);
typedef void (*set_fn)(void *store, unsigned id, int value);
typedef void (*app_ref_fn)(uint8_t *app, const void *ref);
typedef void (*sync_fn)(uint8_t *app, const void *ref, unsigned layer);
typedef int (*fmt_fn)(char *buf, unsigned size, const char *fmt, ...);
typedef void (*steplen_fn)(int64_t *out, uint8_t *seq);
typedef void (*wset_fn)(uint8_t *w, unsigned v);
typedef void (*label_fn)(uint8_t *w, const char *text);
typedef void (*page_fn)(uint8_t *view, unsigned on);
typedef int (*popup_fn)(uint8_t *popup, int pos, int a, int b);
typedef int (*msg_fn)(uint8_t *view, const uint16_t *msg);
typedef void (*post_fn)(uint8_t *queue, const void *msg);

#define fw_cell       ((cell_fn)FN(0x08097ce8))
#define fw_pad_store  ((pad_store_fn)FN(0x08098d0c))
#define fw_get        ((get_fn)FN(0x08093e9c))
#define fw_set        ((set_fn)FN(0x08093ecc))   /* a store's entry (only one already there) */
#define fw_snapshot   ((app_ref_fn)FN(0x08098254))  /* 4 layers -> the grid's UNDO buffer, as a mode switch / paste */
#define fw_sync       ((sync_fn)FN(0x080985a0))  /* a layer to the engine, as every stock edit path */
#define fw_fmt        ((fmt_fn)FN(0x080c89f4))
#define fw_step_ticks ((steplen_fn)FN(0x0805cac0))
#define fw_btn_on     ((wset_fn)FN(0x080a3e00))   /* a button's on state (+ 0x96), redrawn */
#define fw_hide       ((wset_fn)FN(0x080bd24c))   /* a widget's hidden byte (+ 0x30), it and its parent redrawn */
#define fw_label      ((label_fn)FN(0x080a3dec))  /* a button's text (copied), redrawn */
#define fw_event_page ((page_fn)FN(0x080c0480))
#define fw_popup_value ((popup_fn)FN(0x080bd74e)) /* a list popup's highlighted entry */
#define fw_gui_post   ((post_fn)FN(0x080b5758))   /* app -> GUI queue (app + 0x30) */

int store_last(const void *store, unsigned id);   /* padcol_draw.c: stock's get, from the end */
unsigned padcol_of(const void *store);            /* padcol_draw.c: a pad's Color 1..20, 0 = Auto */
int padcol_index(unsigned colour, int playing);   /* padcol_draw.c: its CLUT entry (0 for Auto) */
uint8_t *j3_block_b2(void);                       /* padshape.c */

#define APP          ((uint8_t *)0x24020088u)
#define APP_IDS      0xe808u      /* the app's event id counter */
#define APP_DIRTY    0x8cc4u      /* the project has changed */
#define APP_CELLS    0x1c00u      /* sequence cells: row x 0x370 + col x 0xb0 (+ layer x 0x2c) */
#define REGISTRY     (*(uint8_t *const volatile *)0x2401f4fcu)   /* stock's parameter registry: id x 0x1c */
#define REG_NAMES    8
#define REG_COUNT    0xc
#define REF_TAG      0x080eaf38u
#define MSG_TAG      0x080cfba4u
#define STEP_TICKS   ((const float *)0x080eca6cu)               /* Step Len -> quarter notes (960 ticks each) */
#define STEP_LEN_NAMES ((const char *const *)0x080ecaa8u)       /* Step Len's list */
#define STEP_LENS    15

#define P_MODE       0xb7u
#define P_EUCLID     0x195u       /* bank 1: name.c / padcolour.c / j3_xml.c */
#define P_LAYER      0xc0u
#define P_COUNT      0x86u
#define P_LEN        0x85u
#define P_BEAT       0x88u
#define P_COLOR      0x181u
#define EU_STEPS     64u          /* EUCLID's longest loop (2.6): a longer pattern layer plays its first 64 steps here */
#define KEEP_SHIFT   8            /* a layer's 0x195, bits 8..: its Step Count before EUCLID made it 64 (0 = none);
                                     bits 0..7 of layer 0's: the flag */
#define ENGINE       0x2400a9c0u  /* the engine object stock's app set posts a setting to (FUN_0809fa50) */
typedef void (*setpost_fn)(uint32_t engine, uint32_t cell, unsigned id, int value, int a, int layer);
#define fw_set_post  ((setpost_fn)FN(0x0804c59c))   /* one setting to the engine (message 0x39), as stock's app set */

/* the piano view (GUI + 0x45e40) */
#define V_ROLL       0x38u
#define V_REF        0xb490u      /* the shown sequence's ref: {tag, id} */
#define V_EVENT      0xb8b2u      /* the Event page is on */
#define V_EVENT_BTN  0xb81cu
#define V_EDIT       0xb8bcu      /* the header's Edit button */
#define V_MENU       0xbc10u      /* EDIT's menu: buttons at + 0x34 + i x 0xa0, count at + 0x12f4 */
#define V_MODE_BTN   0xe230u      /* the header's mode button */
#define V_POPUP      0xe2d0u      /* its list popup */
#define W_BOX        0x04u        /* i32 x, y, w, h (y counts up) */
#define W_ID         0x14u
#define W_HIDDEN     0x30u
#define W_TEXT       0x65u
#define R_REDRAW     0xa938u      /* the roll's "redraw me": stock's view tick sets it every frame */
#define MENU_ITEMS   0x12f4u
#define ID_MODE_BTN  0xe6u
#define ID_SCALE     0x7e1u       /* pianofold.c: EDIT's Fold Scale */
#define MSG_KNOB     0x32u
#define MSG_REFRESH  0x66u
#define MSG_SET      0x6eu
#define COUNTS       400          /* encoder counts per detent */

/* the header's geometry: stock's (its constructor; test_euclid.py checks it) and EUCLID's. "EUCLID" in the big font is
   70 px of glyphs in a 72 px text cell: the mode button takes 73 px (glyphs 80..149 inside 78..150), Edit keeps its right
   edge (202) and its text cell (48 px) whole in 152..202; every other button stays */
#define MODE_X 78
#define MODE_W 62
#define EDIT_X 141
#define EDIT_W 62
#define EU_MODE_W 73
#define EU_EDIT_X (MODE_X + EU_MODE_W + 1)
#define EU_EDIT_W (EDIT_X + EDIT_W - EU_EDIT_X)
#define EDIT_TEXT ((const char *)0x080cf4a8u)  /* stock's "Edit" */

/* seqfix.c's "now" per sequence (backup SRAM): magic, then one {seq, now} slot per cell (row << 2 | col) */
struct eu_clock {
    uint32_t magic;
    struct { const uint8_t *seq; int64_t now; } slot[17];
};
#define CLK         ((const volatile struct eu_clock *)0x38800700u)
#define CLK_MAGIC   0x53514332u
#define RCC_AHB4ENR (*(volatile uint32_t *)0x580244e0u)
#define BKPRAMEN    (1u << 28)
#define SEQMODE_TAG (*(volatile uint32_t *)0x388006f4u)  /* seqmode.c S->tag */
#define SEQ_ID      0x18u
#define SEQ_PLAYING 0xc20u
#define PAT_BASE    0x38u

struct ref { uint32_t tag; uint16_t id, _r; };

struct euclid {                   /* J3 + J3_EUCLID (zeroed at boot) */
    uint32_t mask;                /* bit row x 4 + col: that sequence is EUCLID (flag and PADS), as its last send to the
                                     engine (eu_mode_sent: load, switch, UNDO, paste, New ...) or a flag write here left
                                     it: the screens' slots ask this bit first, so every other sequence pays one test */
    uint16_t pend_cell;           /* a flag to write once the cell reads PADS (KEYS / MIDI / MOD -> EUCLID); stepmod.c
                                     reads this word (with the next) to call eu_frame only then */
    uint8_t pend_flag, pend_age;
    uint16_t cell;                /* the sequence the state below belongs to (0x100 | row << 4 | col), 0 = none */
    uint8_t cur, full;            /* the current ring (pad 0..15); FULL shown */
    uint16_t cursor;              /* the step cursor */
    uint8_t hdr, item;            /* the header's rects are EUCLID's; EDIT's Fold Scale reads Circle On/Off */
    int32_t acc[4];               /* knob counts not yet a detent */
    int16_t hint[16];             /* each ring's rotation as the knobs left it (symmetric patterns), -1 = none */
    uint32_t snap;                /* the ring the last UNDO snapshot was for: 1 << 31 | cell << 8 | pad, 0 = none */
    uint32_t ver;                 /* + 1 at every edit */
    uint32_t drawn;               /* what the roll last drew (eu_sig) */
    uint8_t dirty, _r[3];         /* draw again (refresh, option) */
    uint32_t det_row[EU_W];       /* the current ring's last detection: its row ... */
    uint16_t det_n, det_ok;       /* ... n, found */
    uint16_t det_idx, det_rot;    /* ... the entry and rotation */
    struct eu_list_n list;        /* the type list of list.n (built when n changes) */
    struct eu_scene scene;        /* the last drawn scene (touch reads it) */
};
_Static_assert(sizeof(struct euclid) <= J3_PGM - J3_EUCLID &&
               J3_PGM + J3_PGM_BYTES <= J3_EUCLID + J3_EUCLID_BYTES - STEPMOD_SMQ_BYTES,
               "struct euclid outgrew its J3 slot (after it: pgm.c's struct pgm, stepmod.c's struct smq)");
_Static_assert(__builtin_offsetof(struct euclid, mask) == 0 && __builtin_offsetof(struct euclid, pend_cell) == 4,
               "stepmod.c EU_MASK / EU_PEND read the first two words");

static const char eu_name[] = "EUCLID";
static const char fold_scale[] = "Fold Scale";
static const char circles_on[] = "Circle On";
static const char circles_off[] = "Circle Off";
/* the header's list, display order: the column's four names (stock's fill lays them out), then MIDI, the fifth button
   (display index -> mode: PADS 0, KEYS 1, EUCLID 0 + flag, MOD 3, MIDI 2), and SAVE under it */
static const char *const list_names[4] = {(const char *)0x080ce5f0u, (const char *)0x080ce5f8u, eu_name, "MOD"};
#define MIDI_NAME  ((const char *)0x080cafc0u)
static const uint8_t pick_mode[5] = {0, 1, 0, 3, 2};
#define PICK_SAVE  5              /* ... and SAVE, the sixth (2.8) */
#define LIST_GAP   4              /* stock's gap between the list's buttons (row pitch 44, height 40) */
#define LIST_RIGHT 319            /* the fifth button ends at x 318, inside the screen */

typedef void (*rect_fn)(uint8_t *w, const int32_t *xywh);
typedef void (*wint_fn)(uint8_t *w, int v);
typedef void (*wint2_fn)(uint8_t *w, int a, int b);
typedef void (*child_fn)(uint8_t *parent, uint8_t *w);

/* the popup's two buttons past the column, MIDI and under it SAVE, as stock's fill (FUN_080bd398) makes each of its
   buttons: rect, text, index, then the same calls in the same order; right of the column with stock's gap, on its first
   two rows and as tall as its buttons (the next fill takes out all thirty, whatever the count) */
static void list_more(uint8_t *pop)
{
    for (unsigned k = 0; k < 2; k++) {
        uint8_t *b0 = pop + 0x34 + k * 0xa0u, *b = pop + 0x34 + (4u + k) * 0xa0u;
        const int32_t *r0 = (const int32_t *)(b0 + W_BOX);
        const uint32_t *vt = *(const uint32_t *const *)b;
        int32_t x = r0[0] + r0[2] + LIST_GAP, r[4] = {x, r0[1], LIST_RIGHT - x, r0[3]};
        ((rect_fn)vt[0x20 / 4])(b, r);
        fw_label(b, k ? "SAVE" : MIDI_NAME);
        ((wint_fn)vt[0x24 / 4])(b, 4 + (int)k);
        ((wint_fn)vt[0x38 / 4])(b, 1);
        ((wint_fn)FN(0x080a3ea6))(b, 5);
        ((wint2_fn)FN(0x080a3f0c))(b, 1, 0);
        ((child_fn)FN(0x080aec44))(pop, b);
    }
    *(uint32_t *)(pop + 0x12f4u) = 5;                   /* the modes: SAVE is none, so never the one highlighted */
}

static struct euclid *eu(void)
{
    uint8_t *j = j3_block_b2();
    return j ? (struct euclid *)(j + J3_EUCLID) : 0;
}

static uint8_t *layer0(unsigned id)                  /* id: 0x100 | row << 4 | col (any high bits ignored) */
{
    unsigned row = id >> 4 & 0xfu, col = id & 0xfu;
    return row < 4 && col < 4 ? APP + APP_CELLS + row * 0x370u + col * 0xb0u : 0;
}

/* 0 = not EUCLID, 1 / 2 = EUCLID with / without the guide circles */
static unsigned flag_of(const uint8_t *l0)
{
    if (!l0 || store_last(l0, P_MODE) != 0)
        return 0;
    unsigned f = (unsigned)store_last(l0, P_EUCLID) & 0xffu;
    return !f ? 0 : f == 2 ? 2 : 1;
}

static unsigned view_id(const uint8_t *view)
{
    return 0x100u | (*(const uint16_t *)(view + V_REF + 4) & 0xffu);
}

static unsigned cell_bit(const uint8_t *l0)            /* a layer-0 store's sequence: row x 4 + col */
{
    unsigned off = (unsigned)(l0 - (APP + APP_CELLS));
    return off / 0x370u * 4u + off % 0x370u / 0xb0u;
}

static void mask_of(struct euclid *s, const uint8_t *l0)
{
    uint32_t bit = 1u << cell_bit(l0);
    s->mask = flag_of(l0) ? s->mask | bit : s->mask & ~bit;
}

/* the shown sequence is EUCLID: its bit, then (only then) its store */
int eu_on(const uint8_t *view)
{
    struct euclid *s = eu();
    uint8_t *l0 = layer0(view_id(view));
    return s && l0 && (s->mask >> cell_bit(l0) & 1u) && flag_of(l0) != 0;
}

/* EUCLID's 64 steps (2.6). Entering EUCLID (restore 0), each pattern layer longer than 64 steps keeps its Step Count in its
   own 0x195 (bits 8..: the store saves and loads it, UNDO and the clipboard copy it) and gets 64; leaving (restore 1), a
   layer still at 64 gets its Step Count back (one changed in EUCLID stays). Each change goes to the engine as stock's
   Step Count edit sends it (FUN_0809fa50: the layer's store, then one setting post; the sequence plays on, no relaunch).
   The events stay as they are: past the loop they are silent, as on any shorter Step Count, and play again once the
   length is back. 1 = a Step Count changed. */
static int steps_fit(uint8_t *l0, int restore)
{
    unsigned b = cell_bit(l0), cell = 0x10000u | (b >> 2) << 8 | (b & 3u);
    int changed = 0;
    for (unsigned k = 0; k < 4; k++) {
        uint8_t *st = l0 + k * 0x2cu;
        unsigned v = (unsigned)store_last(st, P_EUCLID), n = (unsigned)store_last(st, P_COUNT), to;
        if (restore) {
            if (!(v >> KEEP_SHIFT))
                continue;
            fw_set(st, P_EUCLID, (int)(v & 0xffu));
            if (n != EU_STEPS)
                continue;
            to = v >> KEEP_SHIFT;
        } else {
            if (n <= EU_STEPS)
                continue;
            fw_set(st, P_EUCLID, (int)((v & 0xffu) | n << KEEP_SHIFT));
            if ((unsigned)store_last(st, P_EUCLID) >> KEEP_SHIFT != n)
                continue;                            /* not kept (no entry): the layer stays as it is */
            to = EU_STEPS;
        }
        fw_set(st, P_COUNT, (int)to);
        fw_set_post(ENGINE, cell, P_COUNT, (int)to, 0, (int)k);
        changed = 1;
    }
    return changed;
}

static void write_flag(uint8_t *l0, unsigned v)
{
    unsigned was = (unsigned)store_last(l0, P_EUCLID) & 0xffu;
    if (!v != !was && steps_fit(l0, !v))
        APP[APP_DIRTY] = 1;
    unsigned old = (unsigned)store_last(l0, P_EUCLID), now = (old & ~0xffu) | v;
    if (old != now) {
        fw_set(l0, P_EUCLID, (int)now);
        APP[APP_DIRTY] = 1;
    }
    struct euclid *s = eu();
    if (s)
        mask_of(s, l0);
}

static void refresh(unsigned id)                     /* the view's refresh (message 0x66), as stock's edits ask it */
{
    struct { uint16_t kind, _r; uint32_t tag; uint16_t cell, _r2; int32_t a, b, c; } m =
        {MSG_REFRESH, 0, MSG_TAG, (uint16_t)id, 0, 0, 0, 0};
    fw_gui_post(APP + 0x30, &m);
}

/* ---- the shown layer ---- */

struct lane {
    struct ref ref;
    uint8_t *store;
    struct eu_list *list;
    uint32_t unit, n, layer, k;   /* k: row << 2 | col */
};

static int lane_of(const uint8_t *view, struct lane *ln)
{
    unsigned id = view_id(view);
    ln->ref.tag = REF_TAG;
    ln->ref.id = (uint16_t)id;
    ln->ref._r = 0;
    ln->k = (id >> 4 & 3u) * 4u + (id & 3u);
    uint8_t *l0 = layer0(id);
    if (!l0)
        return 0;
    ln->layer = (unsigned)store_last(l0, P_LAYER) & 3u;
    ln->store = l0 + ln->layer * 0x2cu;
    ln->list = (struct eu_list *)(ln->store + 0x18);
    uint32_t count = (uint32_t)store_last(ln->store, P_COUNT), len = (uint32_t)store_last(ln->store, P_LEN),
             beat = (uint32_t)store_last(ln->store, P_BEAT);
    if (count < 1 || len >= STEP_LENS)
        return 0;
    ln->n = count > EU_STEPS ? EU_STEPS : count;
    ln->unit = beat ? 960u : (uint32_t)(STEP_TICKS[len] * 960.0f + 0.5f);   /* as the app's own note add */
    return ln->unit > 0;
}

/* the state follows the shown sequence: a new one starts on pad 1, step 1 */
static void own(struct euclid *s, unsigned id)
{
    if (s->cell == id)
        return;
    s->cell = (uint16_t)id;
    s->cur = 0, s->cursor = 0, s->full = 0, s->snap = 0;
    for (int i = 0; i < 16; i++)
        s->hint[i] = -1;
    for (int i = 0; i < 4; i++)
        s->acc[i] = 0;
    s->det_n = 0;
    s->dirty = 1;
}

static void list_for(struct euclid *s, unsigned n)
{
    if (s->list.n != n)
        eu_list_build(n, &s->list);
}

/* the playhead's step in the shown loop, -1 when the sequence is not playing */
static int play_step(const struct lane *ln)
{
    if (!(RCC_AHB4ENR & BKPRAMEN) || CLK->magic != CLK_MAGIC)
        return -1;
    uint8_t *seq = (uint8_t *)CLK->slot[ln->k].seq;
    if (!seq || *(const uint32_t *)(seq + SEQ_ID) != (0x10000u | (ln->k >> 2) << 8 | (ln->k & 3u)))
        return -1;
    if (!seq[0x58] || !seq[0x30] || seq[0x60])
        return -1;                                   /* FUN_0805d8c4's own test before it calls the player */
    const uint8_t *pat = *(uint8_t *const *)(seq + SEQ_PLAYING);
    if (!pat)
        return -1;
    int64_t step = 0;
    fw_step_ticks(&step, seq);
    int64_t rel = CLK->slot[ln->k].now - *(const int64_t *)(pat + PAT_BASE);
    if (step < 1 || step > 0x3fffff || rel < 0 || rel > 0x7fffffff)
        return -1;
    return (int)(((uint32_t)rel / (uint32_t)step) % ln->n);
}

/* what the roll shows, in one word: a change of any of it draws again */
static uint32_t eu_sig(const struct euclid *s, const struct lane *ln, unsigned flag)
{
    uint32_t h = (uint32_t)(play_step(ln) + 1) * 0x9e3779b1u;
    h ^= s->ver * 0x85ebca6bu + ln->list->count * 0xc2b2ae35u + (ln->n << 8 | ln->layer << 4 | flag);
    h ^= (uint32_t)s->cur << 24 ^ (uint32_t)s->cursor << 12 ^ ln->unit * 0x27d4eb2fu ^ (uint32_t)s->full << 30;
    for (unsigned i = 0; i < ln->list->count; i++) {   /* events recorded or changed from elsewhere */
        const struct eu_event *e = ev_at(ln->list, i);
        h = (h ^ (e->start + e->sub * 0x10001u + e->pitch + e->x14 * 0x9e3779b1u)) * 0x01000193u;   /* ratchets */
    }
    return h | 1u;                                   /* never 0: 0 = not drawn yet */
}

/* the current ring's (entry, rotation), kept while its row stays the same */
static int detect_cur(struct euclid *s, const eu_row *row, unsigned n, unsigned *idx, unsigned *rot)
{
    int same = s->det_n == n;
    for (unsigned w = 0; w < EU_W; w++)
        same &= s->det_row[w] == row->w[w];
    if (!same) {
        unsigned i = 0, r = 0;
        s->det_ok = (uint16_t)eu_detect(&s->list, row, s->hint[s->cur], &i, &r);
        s->det_idx = (uint16_t)i, s->det_rot = (uint16_t)r;
        for (unsigned w = 0; w < EU_W; w++)
            s->det_row[w] = row->w[w];
        s->det_n = (uint16_t)n;
    }
    *idx = s->det_idx, *rot = s->det_rot;
    return s->det_ok;
}

static void scene_of(struct euclid *s, const struct lane *ln, unsigned flag)
{
    struct eu_scene *sc = &s->scene;
    unsigned n = ln->n;
    list_for(s, n);
    if (s->cursor >= n)
        s->cursor = 0;
    sc->n = (uint16_t)n;
    sc->cursor = s->cursor;
    sc->play = (int16_t)play_step(ln);
    sc->cur = s->cur;
    sc->circles = flag == 1;
    sc->full = s->full;
    sc->spare[0] = sc->spare[1] = 0;
    eu_rows_all(ln->list, ln->unit, n, sc->ring);
    sc->rt = 0;                                      /* the current ring's ratcheted steps: marked on their dots */
    for (unsigned w = 0; w < EU_W; w++)
        sc->rt_hit[w] = 0;
    for (unsigned i = 0, loop = ln->unit * n; i < ln->list->count; i++) {
        const struct eu_event *e = ev_at(ln->list, i);
        if (ev_pad(e) == s->cur && e->start < loop && rt_hits(e->x14, 0) > 1) {
            unsigned st = e->start / ln->unit;
            sc->rt_hit[st >> 5] |= 1u << (st & 31u);
            sc->rt = 1;
        }
    }
    for (unsigned p = 0; p < 16; p++) {
        struct eu_ring *r = &sc->ring[p];
        struct ref pr = {REF_TAG, (uint16_t)((p >> 2) << 4 | (p & 3u)), 0};
        int c = padcol_index(padcol_of(fw_pad_store(APP, &pr)), 0);
        r->colour = (uint8_t)(c ? c : 5);            /* Auto: stock's cyan */
        r->pad = (uint8_t)p;
        r->spare = 0;
        unsigned any = 0;
        for (unsigned w = 0; w < EU_W; w++)
            any |= r->hit[w];
        r->shown = any || p == s->cur;
    }
    /* the panel's texts */
    struct ref pr = {REF_TAG, (uint16_t)((s->cur >> 2) << 4 | (s->cur & 3u)), 0};
    char nm[NAME_MAX + 1];
    if (name_get(fw_pad_store(APP, &pr), nm))
        fw_fmt(sc->name, sizeof sc->name, "Pad %d: %s", s->cur + 1, nm);
    else
        fw_fmt(sc->name, sizeof sc->name, "Pad %d", s->cur + 1);
    eu_row row;
    for (unsigned w = 0; w < EU_W; w++)
        row.w[w] = sc->ring[s->cur].hit[w];
    unsigned idx, rot, h = eu_pop(&row);
    sc->rot = 0;
    if (!detect_cur(s, &row, n, &idx, &rot)) {
        fw_fmt(sc->type, sizeof sc->type, "CUSTOM %d/%d", h, n);
    } else {
        struct eu_entry e;
        eu_entry(&s->list, idx, &e);
        int sr = rot > n / 2 ? (int)rot - (int)n : (int)rot;
        sc->rot = (int16_t)sr;
        if (!idx)
            fw_fmt(sc->type, sizeof sc->type, "OFF");
        else if (e.named >= 0)
            fw_fmt(sc->type, sizeof sc->type, "%s %d/%d", eu_named[e.named].label, h, n);
        else if (e.label >= 0)
            fw_fmt(sc->type, sizeof sc->type, "E(%d,%d) %s", h, n, eu_named[e.label].label);
        else
            fw_fmt(sc->type, sizeof sc->type, "E(%d,%d) rot %c%d", h, n, sr < 0 ? '-' : '+', sr < 0 ? -sr : sr);
    }
    unsigned len = (unsigned)store_last(ln->store, P_LEN);
    fw_fmt(sc->len, sizeof sc->len, "%d steps %s", n, len < STEP_LENS ? STEP_LEN_NAMES[len] : "");
}

/* ---- the roll's slots (stepmod.c hands them over when eu_on) ---- */

void eu_roll_draw(uint8_t *view)
{
    struct euclid *s = eu();
    struct lane ln;
    unsigned flag = flag_of(layer0(view_id(view)));
    if (!s || !lane_of(view, &ln))
        return;
    own(s, ln.ref.id);
    uint32_t sig = eu_sig(s, &ln, flag);             /* before: a step the playhead reaches meanwhile draws again */
    scene_of(s, &ln, flag);
    eu_draw(&s->scene);
    s->drawn = sig;
    s->dirty = 0;
}

/* after stock's tick: the full roll stock's view tick asks for every frame is dropped; a change asks for both passes
   (both LTDC layers hold the opaque box: the top one, the partial pass's, would hide a change drawn on the bottom one) */
void eu_roll_tick(uint8_t *view, uint8_t *dirty)
{
    struct euclid *s = eu();
    struct lane ln;
    if (!s || !lane_of(view, &ln))
        return;
    own(s, ln.ref.id);
    if (s->dirty || eu_sig(s, &ln, flag_of(layer0(ln.ref.id))) != s->drawn)
        dirty[0] = dirty[1] = 1;
}

/* the engine's copy of the shown layer: the cell's engine id (FUN_080985a0's: 0x10000 | row << 8 | col), the layer */
static void to_of(const struct lane *ln, struct eu_to *to)
{
    unsigned id = ln->ref.id;
    to->cell = (id & 0xfu) | ((id & 0x1fffu) >> 8) << 16 | ((id & 0xffu) >> 4) << 8;
    to->layer = ln->layer;
}

/* the edit is done: the engine has each changed event already (sent = 1; else it gets the layer again, FUN_080985a0),
   the project is changed, the roll draws again. A playing sequence plays on, as after a stock roll edit. */
static void edited(struct euclid *s, const struct lane *ln, int sent)
{
    if (!sent)
        fw_sync(APP, &ln->ref, ln->layer);
    APP[APP_DIRTY] = 1;
    s->ver++;
}

static void toggle(struct euclid *s, const struct lane *ln, unsigned pad, unsigned step)
{
    struct eu_to to;
    to_of(ln, &to);
    s->snap = 0;                                     /* a tap is not part of a knob's run */
    s->full = !eu_toggle(ln->list, pad, ln->unit, ln->n, step, (uint32_t *)(APP + APP_IDS), &to);
    if (!s->full)
        edited(s, ln, 1);
    s->ver++;
}

void eu_roll_down(uint8_t *view, const int32_t *pt)
{
    struct euclid *s = eu();
    struct lane ln;
    if (!s || !lane_of(view, &ln) || s->cell != ln.ref.id || s->scene.n != ln.n)
        return;                                      /* nothing drawn for this sequence yet */
    int pad = 0, step = 0, r = eu_hit(&s->scene, pt[0], 239 - pt[1], &pad, &step);
    if (r == 1 && (unsigned)pad < 16u && (unsigned)step < ln.n) {
        s->cur = (uint8_t)pad;
        s->cursor = (uint16_t)step;
        toggle(s, &ln, (unsigned)pad, (unsigned)step);
    } else if (r == 2) {
        toggle(s, &ln, s->cur, s->cursor);
    }
}

/* the UNDO snapshot: once per run of TR / BL detents on a ring */
static void snapshot(struct euclid *s, const struct lane *ln)
{
    uint32_t key = 1u << 31 | (uint32_t)ln->ref.id << 8 | s->cur;
    if (s->snap == key)
        return;
    fw_snapshot(APP, &ln->ref);
    SEQMODE_TAG = 0;                                 /* the UNDO buffer no longer holds what a mode switch cleared */
    s->snap = key;
}

static void knob(struct euclid *s, const struct lane *ln, unsigned k, int d)
{
    unsigned n = ln->n;
    struct eu_to to;                                 /* the engine's copy: worked out by TR / BL only, when they edit */
    list_for(s, n);
    if (s->cursor >= n)
        s->cursor = 0;
    if (k == 0) {                                    /* TL: the current ring, pads 1..16, clamped */
        int p = (int)s->cur + d;
        s->cur = (uint8_t)(p < 0 ? 0 : p > 15 ? 15 : p);
        s->full = 0;
    } else if (k == 3) {                             /* BR: the cursor around the ring, wrapping */
        int c = ((int)s->cursor + d) % (int)n;
        s->cursor = (uint16_t)(c < 0 ? c + (int)n : c);
    } else if (k == 2) {                             /* TR: the type */
        eu_row row, out;
        unsigned idx, rot;
        eu_row_of(ln->list, s->cur, ln->unit, n, &row);
        int dir = d > 0 ? 1 : -1;
        for (int i = d > 0 ? d : -d; i > 0; i--) {
            eu_turn(&s->list, &row, dir, s->hint[s->cur], &out, &idx, &rot);
            s->hint[s->cur] = (int16_t)rot;
            if (eu_eq(&out, &row))
                continue;
            snapshot(s, ln);
            to_of(ln, &to);
            s->full = !eu_write_row(ln->list, s->cur, ln->unit, n, &out, (uint32_t *)(APP + APP_IDS), &to);
            if (s->full)
                break;
            row = out;
            edited(s, ln, 1);
        }
    } else {                                         /* BL: rotate the ring one step per detent, wrapping */
        eu_row row;
        eu_row_of(ln->list, s->cur, ln->unit, n, &row);
        if (eu_pop(&row)) {
            snapshot(s, ln);
            to_of(ln, &to);
            int sent = eu_rotate_row(ln->list, s->cur, ln->unit, n, d, &to);
            if (s->hint[s->cur] >= 0) {
                int h = ((int)s->hint[s->cur] + d) % (int)n;
                s->hint[s->cur] = (int16_t)(h < 0 ? h + (int)n : h);
            }
            edited(s, ln, sent);
        }
    }
    s->ver++;
}

static uint8_t *menu_item(uint8_t *view, unsigned id)
{
    uint8_t *menu = view + V_MENU;
    unsigned c = *(const uint32_t *)(menu + MENU_ITEMS);
    for (unsigned i = 0; i < c && i < 30; i++) {
        uint8_t *b = menu + 0x34 + i * 0xa0;
        if (*(const uint32_t *)(b + W_ID) == id)
            return b;
    }
    return 0;
}

static int same_text(const uint8_t *w, const char *t)
{
    const char *a = (const char *)w + W_TEXT;
    while (*a && *a == *t)
        a++, t++;
    return *a == *t;
}

static void relabel(uint8_t *w, const char *t)
{
    if (w && !same_text(w, t))
        fw_label(w, t);
}

/* a header button's x and width; its text placed again (a label is placed when it is set) */
static void set_box(uint8_t *w, int32_t x, int32_t width, const char *text)
{
    int32_t *b = (int32_t *)(w + W_BOX);
    if (b[0] != x || b[2] != width) {
        char t[16];
        int i = 0;
        if (!text) {                                 /* its own text, as stock's refresh just set it */
            for (const char *a = (const char *)w + W_TEXT; i < 15 && a[i]; i++)
                t[i] = a[i];
            t[i] = 0;
            text = t;
        }
        b[0] = x, b[2] = width;
        fw_label(w, text);
        fw_hide(w, w[W_HIDDEN]);                    /* it and the header behind it drawn again */
    } else if (text) {
        relabel(w, text);
    }
}

/* the header and EDIT as a EUCLID sequence shows them (after stock's refresh) */
static void eu_header(struct euclid *s, uint8_t *view, unsigned flag)
{
    set_box(view + V_MODE_BTN, MODE_X, EU_MODE_W, eu_name);
    set_box(view + V_EDIT, EU_EDIT_X, EU_EDIT_W, EDIT_TEXT);
    s->hdr = 1;
    relabel(menu_item(view, ID_SCALE), flag == 2 ? circles_off : circles_on);
    s->item = 1;
    if (view[V_EVENT_BTN + W_HIDDEN] != 1)
        fw_hide(view + V_EVENT_BTN, 1);              /* no Event page, as MOD: velocity / PLAY are PADS view's */
    if (view[V_EVENT]) {
        fw_btn_on(view + V_EVENT_BTN, 0);
        fw_event_page(view, 0);
    }
}

/* any other sequence shown: the header and EDIT as stock has them */
void eu_plain(uint8_t *view)
{
    struct euclid *s = eu();
    if (!s)
        return;
    if (s->hdr) {
        set_box(view + V_MODE_BTN, MODE_X, MODE_W, 0);
        set_box(view + V_EDIT, EDIT_X, EDIT_W, EDIT_TEXT);
        s->hdr = 0;
    }
    if (s->item) {
        relabel(menu_item(view, ID_SCALE), fold_scale);
        s->item = 0;
    }
}

/* the view's message slot for a EUCLID sequence (stepmod.c view_msg) */
int eu_view_msg(uint8_t *view, const uint16_t *msg, msg_fn stock)
{
    struct euclid *s = eu();
    struct lane ln;
    if (msg[0] == MSG_KNOB && !view[V_EVENT]) {
        unsigned k = msg[6];
        if (!s || k > 3 || !lane_of(view, &ln))
            return 0;
        own(s, ln.ref.id);
        int acc = s->acc[k] + (int16_t)msg[8], d = acc / COUNTS;
        s->acc[k] = acc - d * COUNTS;
        if (d)
            knob(s, &ln, k, d);
        return 0;
    }
    int r = stock(view, msg);
    if (s && msg[0] == MSG_REFRESH) {
        unsigned flag = flag_of(layer0(view_id(view)));
        if (flag) {
            own(s, view_id(view));
            eu_header(s, view, flag);
            s->dirty = 1;                            /* the draw loads the shades first (eu_draw -> eu_palette) */
        }
    }
    return r;
}

#define VIEW_VT      0x080f1658u  /* the piano view's flash vtable: slot 12 = pianofold.c pf_view_msg (patches/master.py) */

/* A list pick that leaves the stored mode as it is, where EUCLID is involved (2.6). Stock hands every pick of 0xb7 to the
   app's set (FUN_0809fa50 case 0xb7, reached from the list's notify through FUN_080aed14 and the app's 0x6e, in the
   same call): with the class unchanged it sets the countdown app + 0xeaa0 = 10, writes the same value, sends the 4
   layers to the engine again (FUN_080985a0 @0x0809ff2e..0x0809ff3e: every layer-0 setting is posted, and the engine
   relaunches a playing sequence on 0xb7 / 0xbe / 0xc0: the hits due are lost), then posts the cell's refresh (0x66,
   a = 1: the roll laid out again) and marks the project changed. Here only what shows is done, in stock's order:
   that refresh and the mark; from the roll's list (view), then what its notify does after its post (the mode button
   off, 0x080c0ae4) and the view's own refresh as every pick here asks it. Nothing reaches the engine: the sequence
   plays on. */
static void same_pick(uint8_t *view, unsigned id)
{
    struct { uint16_t kind, _r; uint32_t tag; uint16_t cell, _r2; int32_t a, b, c; } m =
        {MSG_REFRESH, 0, MSG_TAG, (uint16_t)id, 0, 1, 0, 0};
    fw_gui_post(APP + 0x30, &m);
    APP[APP_DIRTY] = 1;
    if (view) {
        fw_btn_on(view + V_MODE_BTN, 0);
        refresh(id);
    }
}

#define TAB_VT       0x080f00c4u  /* the parameter view's flash vtable (stepmod.c puts its copy in): notify FUN_080a7c34 */
#define TAB_CELL     0x12acu      /* ... the cell it shows (FUN_080a7ec8) */

/* The parameter view's notify (a pad's tabs; a sequence's Seq tab: its mode row is stock's list of the registry's four
   names, PADS for a EUCLID sequence). Stock posts every pick as the app's 0x6e and returns 0 (0x080a7c60..0x080a7c90).
   PADS picked on a EUCLID sequence leaves the stored mode and the flag as they are: same_pick, without the roll's
   part. Everything else: stock's. */
int eu_tab_notify(uint8_t *view, const uint16_t *msg)
{
    unsigned id = *(const uint16_t *)(view + TAB_CELL);
    if ((msg[0] == 0x3c || msg[0] == 0x3d) && *(const uint32_t *)(msg + 8) == P_MODE && !*(const uint32_t *)(msg + 6)
        && (id & 0xff00u) == 0x100u && flag_of(layer0(id))) {
        same_pick(0, id);
        return 0;
    }
    return ((msg_fn)((const uint32_t *)TAB_VT)[12])(view, msg);
}

/* the view's notify slot (every sequence; stepmod.c puts it in the vtable copy): the mode list, EDIT's Circles */
int eu_notify(uint8_t *view, const uint16_t *msg)
{
    msg_fn next = (msg_fn)((const uint32_t *)VIEW_VT)[12];
    struct euclid *s = eu();
    uint32_t a = *(const uint32_t *)(msg + 6), b = *(const uint32_t *)(msg + 8);
    uint8_t *reg = REGISTRY;
    if (!s || !reg)
        return next(view, msg);
    unsigned id = view_id(view);
    uint8_t *l0 = layer0(id);
    if (msg[0] == 2 && (a & 0xffffu) == ID_MODE_BTN && l0) {
        /* the list: stock fills the popup from the registry (FUN_0808e278 / FUN_0808e2a4), which holds the column's
           four names for this one call; then the two buttons beside it (MIDI, SAVE) */
        uint8_t *e = reg + P_MODE * 0x1cu;
        uint32_t names = *(const uint32_t *)(e + REG_NAMES), count = *(const uint32_t *)(e + REG_COUNT);
        *(const char *const **)(e + REG_NAMES) = list_names;
        *(uint32_t *)(e + REG_COUNT) = 4;
        int r = next(view, msg);
        *(uint32_t *)(e + REG_NAMES) = names;
        *(uint32_t *)(e + REG_COUNT) = count;
        if (*(const uint32_t *)(view + V_POPUP + 0x12f4u) == 4)
            list_more(view + V_POPUP);
        unsigned mode = (unsigned)store_last(l0, P_MODE);
        fw_popup_value(view + V_POPUP, flag_of(l0) ? 2 : mode == 2 ? 4 : (int)mode, 0, 0);
        return r;
    }
    if ((msg[0] == 0x3c || msg[0] == 0x3d) && b == P_MODE && l0) {
        if (a == PICK_SAVE) {                        /* not a mode: the sequence as a .seq file (the popup hides itself) */
            fw_btn_on(view + V_MODE_BTN, 0);
            slu_save(view, SL_K_SEQ, id);
            return 0;
        }
        /* a pick: display index -> (mode, flag) */
        unsigned want = a < 5 ? pick_mode[a] : a, flag = a == 2, was = (unsigned)store_last(l0, P_MODE);
        if (!was && !want && (flag || flag_of(l0))) {
            /* PADS <-> EUCLID, EUCLID -> EUCLID: the stored mode stays PADS, only the flag moves (2.6) */
            write_flag(l0, flag ? (flag_of(l0) ? flag_of(l0) : 1u) : 0u);
            same_pick(view, id);
            return 0;
        }
        uint32_t m[6];
        for (int i = 0; i < 6; i++)
            m[i] = ((const uint32_t *)msg)[i];
        m[3] = want;
        if (!flag && want == 0)
            write_flag(l0, 0);                       /* KEYS / MIDI / MOD -> PADS, stock's PADS -> PADS */
        else if (flag && was != 0) {
            s->pend_cell = (uint16_t)id;             /* after the switch (its UNDO backup holds the old cell) */
            s->pend_flag = 1;
            s->pend_age = 0;
        }
        int r = next(view, (const uint16_t *)m);
        refresh(id);
        return r;
    }
    if ((msg[0] == 1 || msg[0] == 2) && msg[6] == ID_SCALE && flag_of(l0)) {
        if (msg[0] == 2) {                           /* Circle On <-> Off, saved with the sequence */
            unsigned f = flag_of(l0) == 1 ? 2 : 1;
            write_flag(l0, f);
            relabel(menu_item(view, ID_SCALE), f == 2 ? circles_off : circles_on);
            fw_hide(view + V_MENU, 1);               /* as Fold Scale: close the menu, EDIT up */
            fw_btn_on(view + V_EDIT, 0);
            s->dirty = 1;
        }
        return 0;
    }
    return next(view, msg);
}

/* once a GUI frame (stepmod_frame): a flag waiting for its cell to become PADS */
void eu_frame(void)
{
    struct euclid *s = eu();
    if (!s)
        return;
    uint8_t *l0 = s->pend_cell ? layer0(s->pend_cell) : 0;
    if (l0 && store_last(l0, P_MODE) == 0) {
        write_flag(l0, s->pend_flag);
        refresh(s->pend_cell);
    } else if (l0 && ++s->pend_age <= 30) {
        return;                                      /* not yet */
    }
    s->pend_cell = 0, s->pend_flag = 0, s->pend_age = 0;   /* done, or the switch never happened: the word 0 again */
}

/* seqfix.c sm_mode -> stepmod.c sm_mode_b2: a cell's mode as it goes to the engine. A flag left on a cell that is not
   PADS any more (KEYS / MIDI / MOD picked, the auto mode, the Seq tab) goes; this runs after the switch's backup. */
void eu_mode_sent(unsigned row, unsigned col, uint32_t mode)
{
    struct euclid *s = eu();
    if (!s || row >= 4 || col >= 4)
        return;
    uint8_t *l0 = APP + APP_CELLS + row * 0x370u + col * 0xb0u;
    unsigned v = (unsigned)store_last(l0, P_EUCLID);
    if (mode != 0 && v) {
        steps_fit(l0, 1);                            /* its Step Counts back first (they stay in the layers' 0x195) */
        fw_set(l0, P_EUCLID, 0);
    } else if (mode == 0 && (v & 0xffu)) {
        steps_fit(l0, 0);                            /* a EUCLID sequence loaded, pasted or restored longer than 64 */
    }
    mask_of(s, l0);                                  /* the screens' bit follows every send */
}

/* A sequence's screen (screens 0x1f..0x21) and its step screen (0x17) each have a Step Count row knob (stock's, built
   from the registry: 1..256). Shown on a EUCLID sequence it stops at 64: its range (+ 0x14c / + 0x150) is set again by
   stock's own range setter (FUN_080b09e4: the turn's clamp follows it), then its value as stock's refresh sets it (the
   layer's Step Count, FUN_080b0790), once a GUI frame before the next message (the GUI loop handles one message per
   frame: 0x08043e28..0x08043e50), so a knob rebuilt by a refresh is set again before any turn reaches it; its draw shows
   labels only (the same text). On any other sequence the registry's top is put back the same way. stepmod_frame calls
   this while a sequence is EUCLID, and on the frame after the last one leaves EUCLID (mask 0: the shown knob's top back
   while its screen stays open), with the mask (struct euclid's first word: bit row x 4 + col); a knob already right
   costs a few loads. */
typedef void (*krange_fn)(uint8_t *knob, int lo, int hi);
typedef void (*kvalue_fn)(uint8_t *knob, int v);
#define fw_knob_range ((krange_fn)FN(0x080b09e4))
#define fw_knob_value ((kvalue_fn)FN(0x080b0790))
#define VT_SEQ       0x080f0f50u  /* ccvis.c: the sequence's screen, its ref at + 0x12ac, Step Count's knob at + 0xa08 */
#define VT_STEPS     0x080f0084u  /* ... its step screen, its ref at + 0x38, Step Count's knob at + 0xe90 */
#define RK_ID        0x14u
#define RK_HI        0x150u
#define REG_HI       0x14u
void eu_knobs(uint8_t *gui, uint32_t mask)
{
    uint8_t *view = gui ? *(uint8_t *const *)(gui + 0x2b4) : 0, *reg = REGISTRY;
    uint32_t vt = view ? *(const uint32_t *)view : 0u;
    if ((vt != VT_SEQ && vt != VT_STEPS) || !reg)
        return;
    unsigned id = *(const uint16_t *)(view + (vt == VT_SEQ ? 0x12acu : 0x38u));
    uint8_t *knob = view + (vt == VT_SEQ ? 0xa08u : 0xe90u), *l0 = layer0(id);
    if ((id & 0xffccu) != 0x100u || *(const uint16_t *)(knob + RK_ID) != P_COUNT || !l0)
        return;
    int32_t top = *(const int32_t *)(reg + P_COUNT * 0x1cu + REG_HI);
    if (mask >> ((id >> 4 & 3u) * 4u + (id & 3u)) & 1u)
        top = top > (int32_t)EU_STEPS ? (int32_t)EU_STEPS : top;
    if (*(const int32_t *)(knob + RK_HI) != top) {
        fw_knob_range(knob, *(const int32_t *)(knob + RK_HI - 4), top);
        fw_knob_value(knob, store_last(l0 + ((unsigned)store_last(l0, P_LAYER) & 3u) * 0x2cu, P_COUNT));
    }
}
