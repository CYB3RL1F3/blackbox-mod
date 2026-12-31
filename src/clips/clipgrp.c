/*
 * CYBER2.10: the 16 pads as a .clipgrp file (saveload.h). Flash bank 2, leaf code. clipfile.c says how one pad is written,
 * read, emptied and filled; this is the 16 at once.
 *
 * THE FILE: the 16 pads' <cell>s with their real row and column, the empty ones too (with their settings and sends), each
 * exactly as a .clip holds one; then a type="asset" <cell> per zone of every Multisample, its row the project's zone number,
 * its pad in asssrcrow / asssrccol. A pad being recorded is written with no WAV. Mutes, Solo, FX 1-4's own settings, EQ,
 * sequences and tempo are not in it. The writing works from a copy in stock's load block (LOAD_BLOCK), as a .clip's.
 *
 * READ (disk task, the Wavetable's hold on), a bit a pass, so the streams are served in between, nothing of the project
 * touched until all of it is good:
 *   LOOK   the file from end to end, a buffer a pass (scan): 16 to 16 + 576 whole <cell>s and nothing else, the biggest one's
 *          room in the parser, the room for the LIVE REC takes' texts. A cut or foreign file ends here
 *   CELLS  the <cell>s into the load block, one a pass (small ones a few at a time), each parsed on its own: the room is
 *          that of one cell, not of the file. A take's text is put aside: its lane is one of the 16 the grid that still
 *          plays may hold
 *   WAVS   one looked for a pass. Missing ones do not stop it: SL_SOME
 *
 * THE EXCHANGE (GUI task, cg_frame):
 *   FADE   the mute of every pad that has something, all together: 8 blocks, or 48 when one of them rings behind it
 *   CLOSE  the 16 emptied in one frame; the disk task closes their files
 *   TAKES  (disk task, cg_late) the takes' texts into the lanes the old pads gave back, their memory freed
 *   PUT    the new pads, one after the other, PUT_BLOCKS a frame. All stay muted
 *   READ   the disk task reads every WAV's start; then the 16 mutes as they were, and every pad whose old one sounded
 *          starts, by a .clip's rules: all in the same frame, so together at the bar or the Launch Quant
 * A project load that comes meanwhile takes the pads (SL_E_BUSY); Pack and Clean wait until the load block is free.
 */
#include <stdint.h>
#include "clips/clipfile.h"
#include "wavetable/wt_voice.h"

#define fw_f_open ((int (*)(void *, const char *, int))FN(0x08086534))
#define fw_f_read ((int (*)(void *, void *, uint32_t, uint32_t *))FN(0x08086866))
#define fw_f_lseek ((int (*)(void *, uint64_t))FN(0x08086d96))
#define fw_f_close ((int (*)(void *))FN(0x08086d76))
#define FIL_BYTES 0x58u
#define FIL_SIZE(f) ((const uint32_t *)((const uint8_t *)(f) + 0x10))  /* 64 bits */
#define fw_halloc ((void *(*)(uint32_t))FN(0x08044404))     /* never fails: it hangs. Always asked for room first */
#define fw_hfree ((void (*)(void *))FN(0x08044470))
#define HEAP_TOP (*(volatile uint32_t *)0x24000088u)
#define PERM_LOW (*(volatile uint32_t *)0x2400008cu)
#define fw_doc_parse ((int (*)(void *, const char *, uint32_t))FN(0x0804b018))
#define fw_dest ((unsigned (*)(const char *))FN(0x0808e368))              /* a <modsource>'s dest -> its parameter */
#define fw_template ((void (*)(uint8_t *, const void *))FN(0x0809aa94))   /* an empty pad's settings, MOD slots too */
#define S_MODSOURCE STR(0x080cbe1c)
#define S_DEST STR(0x080cf0fc)
#define S_SRC STR(0x080cc024)
#define S_SLOT STR(0x080cf114)
#define P_TEMPLATE 0xdf     /* it is still stock's untouched one: a project load sets it up again (FUN_0809cb4c) */
#define BLOCK_PAD(d, id) ((d) + ((id) >> 4) * 0xf0u + ((id) & 3u) * 0x30u)
#define ID(q) ((q) >> 2 << 4 | ((q) & 3u))

/* the parser's room (seqfile.c, saveload.c sl_look): an element, a text, an attribute; its pools; what is left over */
#define TAG_BYTES (0x34u + 0x30u)
#define ATTR_BYTES 0x24u
#define POOLS_BYTES (5u * 0x1010u + 0x800u)
#define ROOM_AFTER 0x4000u
#define GROUP 4096u         /* small cells are read together up to this much text */
#define FILE_MAX 0x4000000u
#define PUT_BLOCKS 5u       /* pads are put in for this many audio blocks of a frame (13 ms), at least one */

enum { G_IDLE, G_BEGIN, G_FADE, G_CLOSE, G_TAKES, G_PUT, G_READ };
enum { R_LOOK, R_CELLS, R_WAVS };
enum { C_NONE, C_END, C_BAD };

struct scan {               /* the tags of the file, a character at a time */
    uint32_t pos;           /* of the next character */
    uint32_t tag, cell;     /* where the tag / the <cell> under way begins */
    uint32_t lt, eq;        /* the tags and values of that <cell> so far */
    uint32_t takes;         /* the room for the takes' texts so far */
    uint32_t val;           /* in a value: how much of it was seen, NOT_LV: it is no take */
    uint8_t quote, open, naming, nn, last, depth;
    uint8_t closed;         /* 1: </session> was there, 2: </document> */
    char name[13];
};
#define NOT_LV 0x80000000u
struct take {               /* a LIVE REC take put aside ("lv": a lane with none yet): whole words */
    uint16_t pad, dest, slot, _r;
    uint32_t size;
    char text[];
};
#define TAKE_ROOM(n) ((sizeof(struct take) + (n) + 1u + 3u) & ~3u)
struct cg {                 /* SL_CLIPS (zeroed when it is taken) */
    volatile uint8_t phase;
    volatile uint8_t full;  /* the load block holds the 16 pads (cg_snap's or cg_read's) */
    volatile uint8_t give;  /* the texts are done with: the disk task's next pass frees them */
    volatile uint8_t lanes; /* takes were given lanes their pads may not have claimed yet */
    uint8_t stage, next, passed;
    uint8_t bare;           /* take_in: the slots with a take have their lanes, now those with none yet */
    uint16_t play, muted, gate, armed;      /* the old pads', a bit each (row * 4 + col) */
    uint16_t pads, zoned;   /* read: the pads seen, those with zones */
    uint16_t all, _r;       /* the pads of the load: the 16, or those of an UNDO */
    uint32_t t0, wait[2];
    uint32_t size;          /* the file's */
    uint32_t off, big, need;    /* the next <cell>; the longest one; the most room one takes */
    uint32_t cells, seen, wav;
    uint8_t *texts;         /* the takes put aside (heap): room, used, given lanes */
    uint32_t room, used, given;
    int32_t send[16][2];
    struct scan s;
};
_Static_assert(sizeof(struct cg) <= SL_SCRIPT - SL_CLIPS, "struct cg outgrew its place (saveload.h)");

static struct cg *cg_of(int take)
{
    uint8_t *s = sl_state(take);
    return s ? (struct cg *)(s + SL_CLIPS) : 0;
}
static const uint8_t *app_pad(unsigned id)
{
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    return fw_pad_cell(APP, &key);
}
static const uint8_t *app_status(unsigned id)
{
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    return fw_pad_status(APP, &key);
}
static int recorded(unsigned id)
{
    const uint8_t *st = app_status(id);
    return st[9] || st[0xb];
}
int cg_in_block(void)
{
    struct cg *g = cg_of(0);
    return g && g->phase != G_IDLE;
}
static void block_empty(uint8_t *d)
{
    for (unsigned q = 0; q < 16u; q++)
        clip_reset(BLOCK_PAD(d, ID(q)));
    clip_zones_reset(d);
}

/* ---- SAVE */
int cg_snap(unsigned id)
{
    struct cg *g = cg_of(1);
    struct cf *c = cf_of(0);
    uint8_t *d = LOAD_BLOCK;
    if (!g || !d)
        return SL_E_ROOM;
    if (id)
        return SL_E_BAD;
    if (g->phase != G_IDLE || c->phase != P_IDLE)
        return SL_E_BUSY;
    c->full = 0;
    g->full = 1;
    block_empty(d);
    for (unsigned q = 0; q < 16u; q++) {
        uint8_t *to = BLOCK_PAD(d, ID(q));
        clip_cell_copy(to, app_pad(ID(q)));
        if (recorded(ID(q)))
            fw_str_clear(to + CELL_NAME);       /* its file is not whole yet */
        else
            clip_path(to + CELL_NAME, fw_abs);
        for (unsigned k = 0; k < 2u; k++)
            g->send[q][k] = clip_send(ID(q), k);
    }
    for (unsigned i = 0; i < N_ASSETS; i++) {
        const uint8_t *a = APP_ASSET(i);
        if (clip_slot_free(a))
            continue;
        unsigned row = (unsigned)fw_get(a, P_ZROW), col = (unsigned)fw_get(a, P_ZCOL);
        if ((row | col) > 3u || !clip_multi(BLOCK_PAD(d, row << 4 | col)))
            continue;
        clip_zone_copy(BLOCK_ASSET(d, i), a, (int)row, (int)col);
        clip_path(BLOCK_ASSET(d, i) + ASSET_NAME, fw_abs);
    }
    return SL_OK;
}

void cg_write(void *prn)
{
    struct cg *g = cg_of(0);
    uint8_t *d = LOAD_BLOCK;
    if (!g || !d || !g->full)
        return;
    for (unsigned q = 0; q < 16u; q++)
        clip_write_pad(prn, BLOCK_PAD(d, ID(q)), (int)(q >> 2), (int)(q & 3u), g->send[q]);
    for (unsigned i = 0; i < N_ASSETS; i++)
        if (!clip_slot_free(BLOCK_ASSET(d, i)))
            clip_write_zone(prn, BLOCK_ASSET(d, i), (int)i);
    g->full = 0;
}

/* the pads a load is about to replace, for its UNDO: from the live cells, for the load block holds what comes. The browser is
   still up in the GUI: no hand on a pad's settings but a CC's (a word) */
void cg_old(void *prn, unsigned pads)
{
    int32_t send[2];
    for (unsigned q = 0; q < 16u; q++)
        if (pads >> q & 1u) {
            for (unsigned k = 0; k < 2u; k++)
                send[k] = clip_send(ID(q), k);
            clip_write_pad(prn, (uint8_t *)app_pad(ID(q)), (int)(q >> 2), (int)(q & 3u), send);
        }
    for (unsigned i = 0; i < N_ASSETS; i++) {
        uint8_t *a = APP_ASSET(i);
        if (clip_slot_free(a))
            continue;
        unsigned id = (unsigned)fw_get(a, P_ZROW) << 4 | (unsigned)fw_get(a, P_ZCOL);
        if (!(id & ~0x33u) && pads >> bit_of(id) & 1u && clip_multi(app_pad(id)))
            clip_write_zone(prn, a, (int)i);
    }
}

/* ---- LOAD, the disk task's part */
static void texts_free(struct cg *g)            /* only while the heap is this task's */
{
    if (g->texts)
        fw_hfree(g->texts);
    g->texts = 0;
    g->room = g->used = g->given = 0;
    g->bare = 0;
    g->give = 0;
}

/* What is between quotes in a tag is no tag; a "<?" ends at "?>"; what our files never have and could hide a tag is refused.
   Down to <cell> every name is checked, inside one the parser does it. C_END: the character ends a <cell> */
static int scan(struct scan *s, uint32_t ch)
{
    uint32_t last = s->last, at = s->pos++;
    s->last = (uint8_t)ch;
    if (s->quote) {
        if (ch != s->quote)
            s->val = s->val >= 2u ? s->val + 1u : ch == (uint32_t)"lv"[s->val] ? s->val + 1u : NOT_LV;
        else {
            if (s->val >= 2u && s->val < NOT_LV)
                s->takes += TAKE_ROOM(s->val);
            s->quote = 0;
        }
        return C_NONE;
    }
    if (ch == '<') {
        if (s->open || s->closed == 2u)
            return C_BAD;
        s->open = s->naming = 1;
        s->nn = 0;
        s->tag = at;
        s->lt++;
        return C_NONE;
    }
    if (!s->open)
        return s->depth && ch > ' ' ? C_BAD : C_NONE;       /* a text: ours have none (before <document>: the BOM) */
    if (s->naming) {
        if (ch > ' ' && ch != '>' && !(ch == '/' && s->nn)) {
            if (s->nn < sizeof s->name - 1u)
                s->name[s->nn++] = (char)ch;                /* (cut, it is none of the names below) */
            return C_NONE;
        }
        s->naming = 0;
        s->name[s->nn] = 0;
        const char *n = s->name;
        unsigned d = s->depth;
        if (!n[0] || n[0] == '!' || (n[0] == '?' && d))
            return C_BAD;
        if (n[0] == '/' ? d <= 3u && !clip_is(n + 1, d == 3u ? S_CELL : d == 2u ? S_SESSION : d ? S_DOCUMENT : "")
                        : n[0] != '?' && d <= 2u &&
                              (s->closed || !clip_is(n, d == 2u ? S_CELL : d ? S_SESSION : S_DOCUMENT)))
            return C_BAD;
        if (d == 2u && n[0] != '/') {
            s->cell = s->tag;
            s->lt = 1;
            s->eq = 0;
        }
    }
    if (ch == '=')
        s->eq++;
    else if (ch == '"' || ch == '\'') {
        s->quote = (uint8_t)ch;
        s->val = 0;
    } else if (ch == '>') {
        s->open = 0;
        if (s->name[0] == '?')
            return last == '?' ? C_NONE : C_BAD;
        if (s->name[0] == '/') {
            s->depth--;
            if (s->depth < 2u)
                s->closed = (uint8_t)(2u - s->depth);
            return s->depth == 2u ? C_END : C_NONE;
        }
        if (last == '/')
            return s->depth == 2u ? C_END : s->depth < 2u ? C_BAD : C_NONE;
        return ++s->depth > 8u ? C_BAD : C_NONE;
    }
    return C_NONE;
}

static uint32_t room_for(uint32_t n, uint32_t lt, uint32_t eq)      /* a text of n characters and its document */
{
    uint32_t need = 2u * (n + 32u) + lt * TAG_BYTES + eq * ATTR_BYTES;
    return need + (need >> 6) + POOLS_BYTES + ROOM_AFTER;
}
static int room_is(uint32_t need) { return HEAP_TOP - PERM_LOW >= need; }

/* the file open at byte `from` (on a sector's start), up to `most` bytes of it in stock's own buffer: the SD's DMA fills it
   (seqfile.c read_cell). SL_OK and how many, or SL_E_* */
static int fetch(struct cg *g, const char *path, uint32_t from, uint32_t most, uint32_t *n)
{
    uint32_t fil[FIL_BYTES / 4], c = READ_SIZE & ~0x1ffu;
    volatile uint32_t *z = fil;
    for (unsigned i = 0; i < FIL_BYTES / 4; i++)
        z[i] = 0;
    fw_wdg(WDG);
    if (fw_f_open(fil, path, 1))
        return SL_E_CARD;
    int r = SL_OK;
    *n = 0;
    if (!from && g->stage == R_LOOK)
        g->size = FIL_SIZE(fil)[1] ? 0xffffffffu : FIL_SIZE(fil)[0];
    if (!g->size || g->size >= FILE_MAX || g->size != FIL_SIZE(fil)[0] || from >= g->size)
        r = SL_E_BAD;                           /* (another size than in the pass before: another file) */
    else {
        c = c > most ? most : c;
        c = c > g->size - from ? g->size - from : c;
        if (fw_f_lseek(fil, from) || fw_f_read(fil, READ_BUF, c, n) || *n != c)
            r = SL_E_CARD;
    }
    fw_f_close(fil);
    return r;
}

/* LOOK, a buffer of it. SL_WAIT: more */
static int look_pass(struct cg *g, const char *path)
{
    struct scan *s = &g->s;
    const uint8_t *buf = READ_BUF;
    uint32_t n;
    int r = fetch(g, path, s->pos, 0xffffffffu, &n);
    if (r != SL_OK)
        return r;
    for (uint32_t i = 0; i < n; i++) {
        int what = scan(s, buf[i]);
        if (what == C_BAD)
            return SL_E_BAD;
        if (what != C_END)
            continue;
        uint32_t len = s->pos - s->cell, need = room_for(len, s->lt, s->eq);
        if (!g->cells++)
            g->off = s->cell;
        g->big = len > g->big ? len : g->big;
        g->need = need > g->need ? need : g->need;
    }
    if (s->pos < g->size)
        return SL_WAIT;
    if (s->closed != 2u || s->open || g->cells < (g->all == 0xffffu ? 16u : 1u))
        return SL_E_BAD;                        /* cut, or another kind of file */
    if (g->cells > 16u + N_ASSETS)
        return SL_E_ZONES;
    g->room = s->takes;
    return room_is(g->need + g->room + GROUP) ? SL_OK : SL_E_ROOM;
}

static int number(void *el, const char *name)
{
    int v = -1;
    void *a = fw_attr(el, name);
    return a && !fw_attr_int(a, &v) ? v : -1;
}

/* the takes of a pad's <cell> put aside, "lv." in their place: a slot that waits for a lane, none taken */
static int texts_out(struct cg *g, void *el, unsigned id)
{
    for (void *e = fw_child(el, S_MODSOURCE); e; e = fw_next(e, S_MODSOURCE)) {
        char *src = (char *)fw_attr_str(e, S_SRC, 0);
        const char *dest = fw_attr_str(e, S_DEST, 0);
        uint32_t n = 0;
        if (!src || src[0] != 'l' || src[1] != 'v' || (src[2] == '.' && !src[3]))
            continue;
        while (src[n])
            n++;
        if (!dest || !g->texts || g->used + TAKE_ROOM(n) > g->room)
            return SL_E_BAD;
        struct take *t = (struct take *)(g->texts + g->used);
        t->pad = (uint16_t)id;
        t->dest = (uint16_t)fw_dest(dest);
        t->slot = (uint16_t)number(e, S_SLOT);
        t->size = TAKE_ROOM(n);
        fw_memcpy(t->text, src, n + 1u);
        for (uint32_t at = 0; at < g->used;) {  /* a slot named twice: the last one stands, as in the loader */
            struct take *b = (struct take *)(g->texts + at);
            if (b->pad == t->pad && b->dest == t->dest && b->slot == t->slot)
                b->pad = 0xffff;
            at += b->size;
        }
        g->used += t->size;
        src[2] = '.';
        src[3] = 0;
    }
    return SL_OK;
}

/* one <cell> into the load block */
static int one(struct cg *g, void *el, uint8_t *d)
{
    const char *type = fw_attr_str(el, S_TYPE, 0), *name = fw_attr_str(el, S_FILENAME, 0);
    int row = number(el, S_ROW), col = number(el, S_COLUMN);
    if (!type)
        return SL_E_BAD;
    fw_wdg(WDG);
    if (clip_is(type, "asset")) {
        if (!name || !name[0])
            return SL_E_BAD;
        if ((unsigned)row >= N_ASSETS || !clip_slot_free(BLOCK_ASSET(d, row)))
            for (row = 0; row < N_ASSETS && !clip_slot_free(BLOCK_ASSET(d, row)); row++)
                ;
        if (row == N_ASSETS)
            return SL_E_ZONES;
        uint8_t *a = BLOCK_ASSET(d, row);
        fw_cell_params(el, a);
        fw_str_set(a + ASSET_NAME, name);
        return ((unsigned)fw_get(a, P_ZROW) | (unsigned)fw_get(a, P_ZCOL)) > 3u ? SL_E_BAD : SL_OK;
    }
    if ((!clip_is(type, "sample") && !clip_is(type, "samtempl")) || ((unsigned)row | (unsigned)col) > 3u || number(el, S_LAYER))
        return SL_E_BAD;
    unsigned id = (unsigned)row << 4 | (unsigned)col, q = bit_of(id);
    uint8_t *cell = BLOCK_PAD(d, id);
    if (g->pads >> q & 1u)
        return SL_E_BAD;
    g->pads |= (uint16_t)(1u << q);
    fw_cell_params(el, cell);
    if ((unsigned)fw_get(cell, P_OUT) > OUT_LAST)
        return SL_E_BAD;                        /* stock looks it up in a table of 9 on the audio task */
    fw_str_set(cell + CELL_NAME, name ? name : "");
    int r = texts_out(g, el, id);
    if (r == SL_OK)
        clip_read_rest(el, cell, g->send[q]);
    return r;
}

/* CELLS: the next <cell>, or a few small ones. SL_WAIT: more */
static int cells_pass(struct cg *g, const char *path, uint8_t *d)
{
    uint32_t most = g->big > GROUP ? g->big : GROUP, n = 0, end = 0, lt = 0, eq = 0, cells = 0;
    if (g->room && !g->texts) {
        if (!room_is(g->need + g->room + GROUP))
            return SL_E_ROOM;
        g->texts = fw_halloc(g->room);          /* kept until the exchange: above all that comes and goes */
    }
    if (!room_is(g->need + GROUP))
        return SL_E_ROOM;
    char *text = fw_halloc(most + 1u);
    struct scan s;
    volatile uint32_t *z = (volatile uint32_t *)&s;
    for (unsigned i = 0; i < sizeof s / 4u; i++)
        z[i] = 0;
    s.depth = 2;
    int r = SL_OK, more = 1;
    while (more) {
        const uint8_t *buf = READ_BUF;
        uint32_t from = g->off + n, skip = from & 0x1ffu, got;
        r = fetch(g, path, from - skip, (most - n + skip + 0x1ffu) & ~0x1ffu, &got);
        if (r != SL_OK)
            break;
        for (uint32_t i = skip; i < got && more; i++) {
            if (!n && buf[i] != '<') {
                g->off++;                       /* what is between two of them: `most` is the longest one, not more */
                continue;
            }
            text[n++] = (char)buf[i];
            int what = scan(&s, buf[i]);
            if (what == C_END) {
                end = n;
                lt += s.lt;
                eq += s.eq;
                cells++;
            }
            more = what != C_BAD && n < most && end < GROUP && g->seen + cells < g->cells;
        }
    }
    text[end] = 0;
    if (r == SL_OK && !end)
        r = SL_E_BAD;                           /* not the file that was looked at */
    if (r == SL_OK && !room_is(room_for(end, lt, eq) - end))
        r = SL_E_ROOM;
    if (r == SL_OK) {
        uint64_t doc[0x170 / 8];
        fw_doc(doc, 1, 0);
        r = fw_doc_parse(doc, text, end) ? SL_E_BAD : SL_OK;
        g->off += end;
        g->seen += cells;
        for (void *el = r == SL_OK ? fw_child(doc, 0) : 0; el && r == SL_OK; el = fw_next(el, 0), cells--)
            r = one(g, el, d);
        if (r == SL_OK && cells)
            r = SL_E_BAD;
        fw_doc_end(doc);
    }
    fw_hfree(text);
    return r;
}

/* all of the file is in the block: zones of a pad that is no Multisample go, a pad with no WAV is an empty one, as in
   stock's loader */
static int settle(struct cg *g, uint8_t *d)
{
    if (g->pads != g->all)
        return SL_E_BAD;
    g->zoned = 0;
    for (unsigned i = 0; i < N_ASSETS; i++) {
        uint8_t *a = BLOCK_ASSET(d, i);
        if (clip_slot_free(a))
            continue;
        unsigned id = (unsigned)fw_get(a, P_ZROW) << 4 | (unsigned)fw_get(a, P_ZCOL);
        if (clip_multi(BLOCK_PAD(d, id)))
            g->zoned |= (uint16_t)(1u << bit_of(id));
        else
            fw_str_clear(a + ASSET_NAME);
    }
    for (unsigned q = 0; q < 16u; q++) {
        uint8_t *cell = BLOCK_PAD(d, ID(q));
        if (cell[8] == T_SAMPLE && fw_empty(cell + CELL_NAME) && !(g->zoned >> q & 1u))
            clip_reset(cell);
    }
    return SL_OK;
}

/* WAVS: the next one. A name that an earlier pad has was looked for already */
static int wavs_pass(struct cg *g, uint8_t *d, struct sl_res *r)
{
    for (; g->wav < 16u + N_ASSETS; g->wav++) {
        unsigned q = g->wav;
        const uint8_t *str = q < 16u ? BLOCK_PAD(d, ID(q)) + CELL_NAME : BLOCK_ASSET(d, q - 16u) + ASSET_NAME;
        if (fw_empty(str) || (q < 16u && clip_multi(BLOCK_PAD(d, ID(q)))))
            continue;
        const char *name = fw_cstr(str);
        unsigned b = 0;
        while (b < q && b < 16u && (fw_empty(BLOCK_PAD(d, ID(b)) + CELL_NAME) || clip_multi(BLOCK_PAD(d, ID(b))) ||
                                    !clip_is(name, fw_cstr(BLOCK_PAD(d, ID(b)) + CELL_NAME))))
            b++;
        if (b < q && b < 16u)
            continue;
        g->wav++;
        int st = clip_wav(name, r);
        return st == SL_OK ? SL_WAIT : st;
    }
    if (!r->more)
        return SL_OK;
    r->more--;                                  /* how many others */
    return SL_SOME;
}

int cg_read(const char *path, struct sl_res *r, uint16_t *pass, unsigned pads)
{
    struct cg *g = cg_of(0);
    struct cf *c = cf_of(0);
    uint8_t *d = LOAD_BLOCK;
    if (!g || !d || g->phase != G_IDLE || c->phase != P_IDLE)
        return SL_E_BUSY;
    int st;
    if (!*pass) {
        *pass = 1;
        texts_free(g);
        volatile uint32_t *z = (volatile uint32_t *)&g->s;
        for (unsigned i = 0; i < sizeof g->s / 4u; i++)
            z[i] = 0;
        g->stage = R_LOOK;
        g->pads = 0;
        g->all = (uint16_t)pads;
        g->big = g->need = g->cells = g->seen = g->wav = 0;
        r->more = 0;
    }
    if (clip_project_waits())
        st = SL_E_BUSY;                         /* it comes next: not after 600 passes */
    else if (g->stage == R_LOOK) {
        st = look_pass(g, path);
        if (st == SL_OK) {
            c->full = 0;
            g->full = 1;
            block_empty(d);
            g->stage = R_CELLS;
            st = SL_WAIT;
        }
    } else if (g->stage == R_CELLS) {
        st = cells_pass(g, path, d);
        if (st == SL_OK && g->seen >= g->cells) {
            st = settle(g, d);
            g->stage = R_WAVS;
        }
        if (st == SL_OK)
            st = SL_WAIT;
    } else
        st = wavs_pass(g, d, r);
    if (st != SL_WAIT && st != SL_OK && st != SL_SOME) {
        texts_free(g);
        g->full = 0;
        r->more = 0;
    }
    return st;
}

/* the next take into a lane of its own (the old pads' are back); then a lane for each slot that has no take yet, while
   there are some. 0: that was all */
static int take_in(struct cg *g, uint8_t *d)
{
    for (; g->bare < 2u; g->bare++, g->given = 0)
        while (g->given < g->used) {
            const struct take *t = (const struct take *)(g->texts + g->given);
            g->given += t->size;
            if (t->pad == 0xffffu || (t->text[2] == 0) != g->bare)
                continue;
            uint8_t *cell = BLOCK_PAD(d, (unsigned)t->pad);
            struct mod *m = *(struct mod *const *)(cell + 0x10);
            for (unsigned n = m ? *(const uint16_t *)(cell + 0x14) : 0u; n; n--, m++)
                if (m->dest == t->dest && (uint16_t)m->slot == t->slot && m->src == LR_CODE_PEND) {
                    g->lanes = 1;
                    m->src = (uint16_t)lr_xml_code(t->text);
                    return 1;
                }
        }
    return 0;
}

/* disk task, each pass, before a command is looked at: what the exchange has for it, and the texts' memory once they are
   done with. The heap is stock's, with no lock: taken as a command takes it (wt_voice.c) */
void cg_late(void)
{
    struct cg *g = cg_of(0);
    if (!g || !(g->give || g->phase == G_TAKES))
        return;
    uint8_t *wt = j3_block_b2() + J3_WT;
    if (!wt_heap_in(wt))
        return;                                 /* the GUI is in it: the next pass */
    if (g->phase != G_TAKES)
        texts_free(g);
    else if (clip_project_waits() || !take_in(g, LOAD_BLOCK)) {
        texts_free(g);
        DMB();
        g->phase = G_PUT;
    }
    wt_fileop_idle(wt);
}

void cg_forget(void)
{
    struct cg *g = cg_of(0);
    if (g) {
        texts_free(g);
        g->full = 0;
    }
}

/* ---- LOAD, the GUI task's part */
static int drop(struct cg *g, int how)
{
    g->full = 0;
    g->give = g->texts != 0;
    DMB();
    g->phase = G_IDLE;
    return how;
}

int cg_ask(void)
{
    for (unsigned q = 0; q < 16u; q++)
        if (!clip_empty(app_pad(ID(q))))
            return 1;
    return 0;
}

int cg_begin(unsigned id)
{
    struct cg *g = cg_of(0);
    struct cf *c = cf_of(0);
    if (!g || !LOAD_BLOCK || g->phase != G_IDLE)
        return SL_E_BUSY;
    g->phase = G_BEGIN;                         /* first, then the look (cg_cancel does the reverse) */
    DMB();
    if (!g->full || id || clip_project_waits() || c->phase != P_IDLE)
        return drop(g, id ? SL_E_BAD : SL_E_BUSY);
    struct lr_state *lr = lr_state();
    if (lr && lr->phase != LR_P_IDLE)
        return drop(g, SL_E_BUSY);              /* LIVE REC runs: the lanes it has touched are missing for the page's takes */
    unsigned zones = 0, room = 0;               /* (an UNDO of one pad: the others keep their zones) */
    for (unsigned i = 0; i < N_ASSETS; i++) {
        const uint8_t *a = APP_ASSET(i);
        zones += !clip_slot_free(BLOCK_ASSET(LOAD_BLOCK, i));
        room += clip_slot_free(a) || g->all >> ((fw_get(a, P_ZROW) & 3) * 4 + (fw_get(a, P_ZCOL) & 3)) & 1u;
    }
    if (zones > room)
        return drop(g, SL_E_ZONES);
    int some = 0, ring = 0;
    g->play = g->muted = g->gate = g->armed = 0;
    for (unsigned q = 0; q < 16u; q++) {
        const uint8_t *cell = app_pad(ID(q)), *st = app_status(ID(q));
        uint16_t bit = (uint16_t)(1u << q);
        if (!(g->all & bit))
            continue;
        if (recorded(ID(q)))
            return drop(g, SL_E_BUSY);
        g->play |= st[8] ? bit : 0;
        g->muted |= st[0xd] ? bit : 0;
        g->gate |= fw_get(cell, P_LAUNCH) == GATE ? bit : 0;
        g->armed |= !clip_playing() && clip_launched(cell) ? bit : 0;
        if (!clip_empty(cell)) {
            some = 1;
            ring |= clip_rings(cell);
        }
    }
    g->play |= (uint16_t)clip_waits(c, g->all);          /* a pad the load before this one was about to start: it goes on with this page's */
    for (unsigned q = 0; q < 16u; q++)
        if (g->all >> q & 1u && !clip_empty(app_pad(ID(q))))
            fw_param(ENG, eng_id(ID(q)), ENG_MUTE, 1, 0, 0);
    g->t0 = AUDIO_BLOCKS + (!some ? 0u : ring ? CF_FADE_RING : CF_FADE + 1u);   /* (+ 1: 16 messages) */
    g->next = 0;
    g->phase = G_FADE;
    return SL_WAIT;
}

static void put(struct cg *g, unsigned q, uint8_t *d)
{
    unsigned id = ID(q);
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    const uint8_t *cell = BLOCK_PAD(d, id);
    clip_put_cell(id, cell, g->send[q]);
    if (g->zoned >> q & 1u)
        for (unsigned i = 0, k; i < N_ASSETS; i++) {
            const uint8_t *a = BLOCK_ASSET(d, i);
            if (!clip_slot_of(a, (int)(q >> 2), (int)(q & 3u)))
                continue;
            for (k = i; k < i + N_ASSETS && !clip_slot_free(APP_ASSET(k % N_ASSETS)); k++)
                ;                               /* its own place; taken (not by one of the 16 pads): the next one free */
            if (k < i + N_ASSETS)
                clip_put_zone(APP_ASSET(k % N_ASSETS), a, (int)(q >> 2), (int)(q & 3u));
        }
    if (cell[8] == T_EMPTY && fw_get(cell, P_TEMPLATE))
        fw_template(APP, &key);
    clip_put_post(id);
}

int cg_frame(void)
{
    struct cg *g = cg_of(0);
    struct cf *c = cf_of(0);
    uint8_t *d = LOAD_BLOCK;
    if (!g || g->phase == G_IDLE)
        return SL_OK;
    if (g->phase == G_TAKES)
        return SL_WAIT;                         /* the disk task's, also when a project load comes: it says when */
    if (clip_project_waits()) {                 /* every pad goes (stock has emptied them already) */
        for (unsigned q = 0; q < 16u; q++)
            fw_param(ENG, eng_id(ID(q)), ENG_MUTE, 0, 0, 0);
        return drop(g, SL_E_BUSY);
    }
    if (g->phase == G_FADE && (int32_t)(AUDIO_BLOCKS - g->t0) < 0)
        return SL_WAIT;
    if (g->phase != G_FADE && !clip_disk_done(g->wait, &g->passed))
        return SL_WAIT;
    if (g->phase <= G_CLOSE) {
        unsigned out = 0;                       /* the 16; then what was put on one of them meanwhile */
        for (unsigned q = g->next; q < 16u; q++)
            if (g->all >> q & 1u && (g->phase == G_FADE || !clip_empty(app_pad(ID(q))))) {
                clip_take_out(ID(q));
                out++;
            }
        if (out) {
            g->t0 = AUDIO_BLOCKS;
            clip_wait_disk(g->wait, &g->passed);
            g->phase = G_CLOSE;
        } else if (AUDIO_BLOCKS - g->t0 >= 4u)  /* (the audio task gives the lanes back in its next tick) */
            g->phase = g->texts ? G_TAKES : G_PUT;
        return SL_WAIT;
    }
    if (g->phase == G_PUT) {
        uint32_t b0 = AUDIO_BLOCKS;
        do {
            if (!(g->all >> g->next & 1u))
                continue;
            if (!clip_empty(app_pad(ID((unsigned)g->next)))) {
                g->phase = G_CLOSE;             /* something was put on it since: out with it first */
                return SL_WAIT;
            }
            put(g, g->next, d);
        } while (++g->next < 16u && AUDIO_BLOCKS - b0 < PUT_BLOCKS);
        if (g->next == 16u) {
            clip_lanes();                       /* (g->lanes stays: a project load can come before the next frame claims them) */
            g->full = 0;                        /* out of the load block */
            clip_wait_disk(g->wait, &g->passed);
            g->phase = G_READ;
        }
        return SL_WAIT;
    }
    unsigned due = 0;
    for (unsigned q = 0; q < 16u; q++)          /* only now: the old pads' voices are gone, the new ones' WAVs are there */
        if (g->all >> q & 1u)
            clip_mute(ID(q), g->muted >> q & 1);
    for (unsigned q = 0; q < 16u; q++)
        due |= (unsigned)clip_goes_on(ID(q), g->play >> q & 1, g->gate >> q & 1, g->armed >> q & 1) << q;
    if (due)
        due &= ~clip_seq_pads();
    for (; due; due &= due - 1u)
        clip_start(c, ID((unsigned)__builtin_ctz(due)));
    g->lanes = 0;
    g->phase = G_IDLE;
    return SL_OK;
}

int cg_waiting(unsigned id)
{
    return !(id & ~0x33u) && cg_in_block() && cg_of(0)->all >> bit_of(id) & 1u;
}

/* disk task (cf_cancel's rules). The texts go and the lanes they took: a project's own takes come next */
int cg_cancel(void)
{
    struct cg *g = cg_of(0);
    if (!g)
        return 0;
    int project = clip_project_waits(), more = 0;
    if (g->phase == G_IDLE) {
        unsigned was = g->full;
        g->full = 0;
        DMB();
        if (g->phase != G_IDLE)
            g->full = (uint8_t)was;             /* it began in between */
        else {
            if (g->texts) {
                g->give = 1;
                cg_late();
                more = g->give;
            }
            if (g->lanes && CMD_RD != CMD_WR && CMD_KIND(CMD_RD) == CMD_LOAD)
                more |= g->lanes = (uint8_t)lr_unload();        /* (once: the load may take several passes) */
            return more;
        }
    }
    return project || g->full;
}
