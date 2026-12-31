/*
 * One sequence as a .seq file (saveload.h): its 4 pattern <cell>s, exactly as a project writes them (fragxml.c), and
 * the replacement of a sequence that plays by another one at the very start of its loop. Original 1010music Blackbox,
 * firmware 3.1.9. Flash bank 2, leaf code: stock at fixed addresses, no bank-1 mod code, no memset / memcpy.
 *
 * WHERE IT WAITS (struct hold, one permanent block of 16 KB, taken at the first save or load): two sets of 4 pattern
 * stores, built as the app's own: SET_LOAD for the file (or UNDO's content) that waits for its loop start, SET_SAVE for
 * the one the disk task writes. A save may so be made while a load waits.
 *
 * READ (sf_read, disk task, the Wavetable's hold on): the file is looked through first (4 <cell>s, their places, their
 * notes, their depth), then read one <cell> a pass with stock's own reader into sequence (0,0) of stock's load block, so
 * the streamer is served between two of them and the heap needs room for one pattern only (its text twice and its
 * nodes, looked at before). Nothing of the project is touched. A setting that picks an entry of one of stock's
 * tables is refused out of its range, a file whose notes did not all arrive too.
 *
 * THE REPLACEMENT. An engine sequence has 32 pattern states (+ 0x320, 0x48 bytes each); stock uses the first 4. The new
 * one's notes and step settings go into states 4..7 by stock's own messages, a queue's worth a frame (never waiting for
 * the audio task), and nothing plays them. Then, in one go, the states 0..3 and 4..7 change places, with the settings:
 *   sounding      sf_wrap, audio task: the player's call of length 0 at the boundary of step 0 (ratchet_play.c
 *                 rt_play_b2), before any note of the new pass has played: the loop's own start, to the sample
 *   not running   the GUI task, inside a critical section (the audio task is the only other hand)
 *   muted         the player is not called: the GUI task, at the first frame after the loop came round, the new one
 *                 put where it would be had it started with the loop
 * What still sounds ends there, with the settings it began with, and the next frame puts the app's side in place: UNDO's
 * copy of the old one, the cell, its modulation, the screen. A cell that does not run shows the new one at once; the
 * engine follows a few frames later. The old notes then go, and the engine's lists are compared with the cell's: an
 * edit made in the frame between the two belongs to the old sequence (UNDO has it) and leaves nothing in the new one.
 *
 * A PATTERN CHANGE that falls in this very block (seq + 0xc24, its time + 0x30): stock's caller has decided on it before
 * the player is called and reads + 0xc24 again after it, so the exchange leaves it alone: stock puts the step back to -1
 * and calls the player for step 0 once more, on the same sample. One that is due later was the old sequence's: dropped.
 *
 * UNDO (sf_undo) after a .seq load goes back the same way, with the CC records stock's UNDO does not keep. That stock's
 * UNDO copy is this load's is known by a mark in a word of it that every other copy clears (the play index of its first
 * list, which nothing reads there). While the file still waits, UNDO takes the load back: nothing had changed yet.
 */
#include "seqs/seqfile.h"
#include "midi/ccabs.h"
#include "scripts/scr.h"
#include "wavetable/wt_voice.h"

enum { SET_LOAD, SET_SAVE, SETS };
#define CAP      32u                      /* a pattern store holds 16 settings */
struct hold {                             /* whole words */
    uint8_t st[SETS][4][LAYER];
    uint32_t entry[SETS][4][CAP][2];
    struct mod mod[SETS][4][MODS];
    struct mod undo[4][MODS];             /* the CC records of the sequence UNDO holds */
    uint32_t undo_n[4];
    uint16_t note[SETS][4][512];
    uint16_t spare[4][512];               /* the first lists of the pattern states 4..7 */
};

enum { IDLE, FILL, SENT, ARMED, SWAPPED, CLEAN };
struct sf {
    uint8_t volatile st;                  /* first: saveload.c's frame asks only this (SL_SEQ) */
    uint8_t volatile drop;                /* 1 a project load, Pack or Clean comes, 2 UNDO took it back, 3 a New project */
    uint8_t undo;                         /* it is UNDO's content that waits */
    uint8_t shown;                        /* the app's side is in place already (the sequence did not run) */
    uint8_t want;                         /* the next one is in SET_LOAD: it starts when this one has cleaned up */
    uint8_t want_undo, again;             /* ... it is UNDO's; UNDO was pressed and SET_LOAD is not free yet */
    uint8_t res;                          /* how the last one ended, for sf_frame */
    uint8_t sent;                         /* cell (0,0) was sent to the engine this frame (sf_sent) */
    uint8_t was_ours;                     /* the mark before this load began: ours, 2 MARK_GONE, 3 MARK_NONE */
    uint8_t was;                          /* the pattern the old one played at the exchange */
    struct seqset s;                      /* the new one's settings, as the engine takes them */
    uint16_t cell, next;                  /* the sequence's id; the one of `want` */
    uint16_t num[4];                      /* the states 4..7: their own numbers, the lists they borrow (an exchange */
    uint32_t spare[4];                    /* leaves them the old patterns' own) */
    uint8_t *seq;                         /* the engine's object */
    uint8_t *volatile arm;                /* ... that takes the states 4..7 at its loop's start */
    struct hold *h;
    uint32_t wp, we, mark;                /* the queues' places after the last post; the block they were found empty */
    uint32_t swap_wp;                     /* the settings' queue at the exchange */
    struct pat *muted;                    /* a muted sequence: its pattern and its loop's start as last seen */
    int64_t base;
    uint8_t emptied, layer;
    uint16_t item;                        /* FILL: the next thing to post */
    uint16_t snap;                        /* the sequence in SET_SAVE */
    uint8_t rd;                           /* the read (disk task): 0 look at the file, 1..4 read a <cell> */
    uint8_t subs;
    struct piece piece[4];
};
_Static_assert(!(sizeof(struct hold) & 3u) && !(SL_BYTES & 3u), "sl_perm zeroes words");
_Static_assert(sizeof(struct sf) <= SL_UI2 - SL_SEQ, "saveload.h gives seqfile.c SL_SEQ .. SL_UI2");

static struct sf *sf(void)
{
    uint8_t *j = j3_block_b2(), *st = j ? *(uint8_t *const *)(j + J3_SL) : 0;
    return st ? (struct sf *)(st + SL_SEQ) : 0;
}

/* 2.13, GUI or disk task: this script's number goes to another file (scr_load.c) */
void sf_drop_source(unsigned code)
{
    const struct sf *f = sf();
    for (unsigned l = 0; f && f->h && l < 4u; l++)
        f->h->undo_n[l] = scr_drop_slots(f->h->undo[l], f->h->undo_n[l], code);
}

/* ---- stores */
static uint8_t *set(struct hold *h, unsigned s, unsigned l) { return h->st[s][l]; }

uint8_t *sf_cell(unsigned id, unsigned l)
{
    struct ref r = {REF_VT, (uint16_t)id, 0};
    return fw_cell(APP, &r, l);
}

/* one pattern store onto another: settings and notes, what stock's copy FUN_08094bb2 gives, without its look through
   the whole list for every note (5.5 million instructions for the longest sequences) */
void sf_copy_settings(uint8_t *to, const uint8_t *from)
{
    uint32_t n = *(const uint16_t *)(from + 0x0a), cap = *(const uint16_t *)(to + 0x0c);
    const uint32_t *s = *(const uint32_t *const *)(from + 4);
    uint32_t *d = *(uint32_t *const *)(to + 4);
    if (n > cap)
        n = cap;
    for (uint32_t i = 0; i < 2u * n; i++)
        d[i] = s[i];
    *(uint16_t *)(to + 0x0a) = (uint16_t)n;
}

void sf_copy(uint8_t *to, const uint8_t *from)
{
    sf_copy_settings(to, from);
    fw_list_clear(to + 0x18);
    event_t ev;
    for (uint32_t i = 0; fw_ev_get(from + 0x18, i, &ev); i++)
        fw_ev_insert(to + 0x18, &ev);
}

uint32_t sf_copy_mods(struct mod *to, const struct mod *from, uint32_t n)
{
    if (!from || !to)
        return 0;
    if (n > MODS)
        n = MODS;
    for (uint32_t i = 0; i < n; i++)
        to[i] = from[i];
    return n;
}

void sf_copy_all(uint8_t *to, uint8_t *from)
{
    sf_copy(to, from);
    *mods_n(to) = (uint16_t)sf_copy_mods(mods(to), mods(from), *mods_n(from));
}

/* GUI: the permanent block, once. SL_OK or why not */
static int take(struct sf *f)
{
    if (f->h)
        return SL_OK;
    if (HEAP_TOP - PERM_LOW < sizeof(struct hold) + ROOM_LEFT)
        return SL_E_ROOM;
    if (*(const volatile uint8_t *)(j3_block_b2() + J3_WT + WTA_HEAP))
        return SL_E_BUSY;                 /* a file command that uses the heap runs: it may need all of it */
    struct hold *h = sl_perm(sizeof *h);
    for (unsigned s = 0; s < SETS; s++)
        for (unsigned l = 0; l < 4; l++) {               /* as the app builds its own (0x08097696, 0x0809a1ee) */
            uint8_t *p = set(h, s, l);
            *(uint32_t *)p = STORE_VT;
            *(uint32_t *)(p + 4) = (uint32_t)h->entry[s][l];
            p[8] = 0x47;
            *(uint16_t *)(p + 0x0c) = CAP;
            *(uint32_t *)(p + 0x10) = (uint32_t)h->mod[s][l];
            list_of(p)[0] = (uint32_t)h->note[s][l];
            list_of(p)[4] = (uint32_t)UI_POOL;
        }
    for (unsigned l = 0; l < 4; l++)
        f->spare[l] = (uint32_t)h->spare[l];
    f->h = h;
    return SL_OK;
}

/* ---- save */
static int is_seq(unsigned id)
{
    return (id & ~0x33u) == 0x100u;
}

int sf_snap(unsigned id)
{
    struct sf *f = sf();
    if (!f || !is_seq(id))
        return SL_E_BUSY;
    int r = take(f);
    if (r != SL_OK)
        return r;
    if (*(const uint32_t *)(UI_POOL + 4) + 4u * NOTES > POOL_MAX)
        return SL_E_ROOM;
    for (unsigned l = 0; l < 4; l++)
        sf_copy_all(set(f->h, SET_SAVE, l), sf_cell(id, l));
    f->snap = (uint16_t)id;
    return SL_OK;
}

void sf_write(void *prn)
{
    struct sf *f = sf();
    if (!f || !f->h)
        return;
    for (unsigned l = 0; l < 4; l++) {
        fx_open(prn, S_CELL);
        fx_sequence(prn, set(f->h, SET_SAVE, l), f->snap >> 4 & 3, f->snap & 3, 1, (int)l);
        fx_close(prn);
    }
}

/* ---- read: disk task */
#define NODE_BYTES (0x34u + 0x30u)        /* saveload.c look(): an element and a text after it, an attribute, a block */
#define ATTR_BYTES 0x24u                  /* begun in each pool, what must stay */
#define POOLS_BYTES (5u * 0x1010u + 0x800u)
#define ROOM_AFTER 0x4000u
#define DEPTH_MAX 8                       /* ours: 3 */

/* the tags as the parser takes them (saveload.c look()): what is between quotes in one is no tag, one that ends in "/>" closes
   nothing; what could hide a tag from this count and is never in ours is refused: "<!", "<?" in a <cell>, a '<' in a tag.
   The file's next n bytes; p[max]: its <cell>s, s->k of them so far */
int sf_scan(struct scan *s, struct piece *p, unsigned max, const uint8_t *buf, uint32_t n)
{
    for (uint32_t i = 0; i < n; i++, s->at++) {
        uint32_t ch = buf[i];
        if (s->quote) {
            if (ch == s->quote)
                s->quote = 0;
            continue;
        }
        if (ch == '<') {
            s->lt++;
            if (s->open)
                return SL_E_BAD;
            s->open = s->tag = 1;                         /* its name follows */
            s->nn = 0;
            if (!s->in)
                s->start = s->at;
        } else if (ch == '=')
            s->eq++;
        else if ((ch == '"' || ch == '\'') && s->open)
            s->quote = ch;
        if (s->tag && ch != '<') {
            int over = ch == ' ' || ch == '>' || ch == '\n' || ch == '\r' || ch == '\t' || (ch == '/' && s->nn);
            uint8_t *name = s->name;
            if (!over && s->nn < 8u)
                name[s->nn++] = (uint8_t)ch;
            uint32_t nn = s->nn;
            if (over || nn == 8u) {
                s->tag = 0;
                if (!nn || name[0] == '!' || (name[0] == '?' && s->in))
                    return SL_E_BAD;
                int cl = nn >= 4u && name[nn - 4u] == 'c' && name[nn - 3u] == 'e' && name[nn - 2u] == 'l' && name[nn - 1u] == 'l';
                if (cl && nn == 4u) {                     /* <cell */
                    if (s->in || s->k == max)
                        return SL_E_BAD;
                    s->in = 1;
                    s->lt = 1;
                    s->eq = s->ev = 0;
                } else if (cl && nn == 5u && name[0] == '/') {
                    if (!s->in)
                        return SL_E_BAD;
                    s->ends = 1;
                } else if (nn == 8u && name[0] == 's' && name[3] == 'e' && name[4] == 'v')
                    s->ev++;                              /* <seqevent */
            }
        }
        if (ch == '>' && s->open) {
            s->open = 0;
            if (s->last != '/' && s->name[0] != '?')
                s->depth += s->name[0] == '/' ? -1 : 1;
            if (s->depth < 0 || s->depth > DEPTH_MAX)
                return SL_E_BAD;
            if (s->ends) {
                struct piece *c = &p[s->k++];
                c->off = s->start;
                c->size = s->at + 1u - s->start;
                c->lt = s->lt;
                c->eq = s->eq;
                c->ev = s->ev;
                if (s->ev > NOTES)
                    return SL_E_BAD;                      /* more than a pattern holds */
                s->in = s->ends = 0;
            }
        }
        s->last = ch;
    }
    return SL_OK;
}

static int look(struct sf *f, const char *path)
{
    uint32_t fil[FIL_BYTES / 4], n = 0;
    uint8_t *buf = *(uint8_t *const *)(DISK + 0x2b0);
    struct scan s;
    int r = SL_OK;
    for (unsigned i = 0; i < sizeof s / 4; i++)
        ((volatile uint32_t *)&s)[i] = 0;
    for (unsigned i = 0; i < FIL_BYTES / 4; i++)
        fil[i] = 0;
    if (fw_f_open(fil, path, 1))
        return SL_E_CARD;
    uint32_t left = FIL_SIZE(fil)[0];
    if (!left || FIL_SIZE(fil)[1])
        r = SL_E_BAD;
    while (r == SL_OK && left) {
        fw_wdg(WDG);
        if (fw_f_read(fil, buf, *(const uint32_t *)(DISK + 0x2b4), &n) || !n || n > left) {
            r = SL_E_CARD;
            break;
        }
        left -= n;
        r = sf_scan(&s, f->piece, 4, buf, n);
    }
    fw_f_close(fil);
    return r != SL_OK ? r : s.k == 4u && !s.in ? SL_OK : SL_E_BAD;
}

static int same(const char *a, const char *b)
{
    while (*a && *a == *b)
        a++, b++;
    return *a == *b;
}

/* a setting that picks an entry of one of stock's tables, or a pattern: out of its range, the file is not one of ours */
static int sound(const uint8_t *store, unsigned l)
{
    if (fw_get(store, P_LEN) > 14u || fw_get(store, P_COUNT) - 1u > 255u)
        return 0;
    return l || (fw_get(store, P_QUANT) <= 12u && fw_get(store, P_MODE) <= STEPMOD_MODE && fw_get(store, P_PAD) <= 15u
                 && fw_get(store, P_ACTIVE) <= 4u && fw_get(store, P_OUT) <= 16u && fw_get(store, P_CHAN) <= 15u);
}

/* a <cell> of the file into the load block. SL_OK, or why not */
int sf_read_cell(const char *path, const struct piece *p, uint8_t *block, uint8_t *seen, int grid)
{
    uint32_t n = p->size, need = 2u * (n + 16u) + p->lt * NODE_BYTES + p->eq * ATTR_BYTES;
    uint32_t fil[FIL_BYTES / 4], done = 0, got = 0, skip = p->off & 0x1ffu;
    uint8_t *buf = *(uint8_t *const *)(DISK + 0x2b0);
    need += (need >> 6) + POOLS_BYTES + ROOM_AFTER;
    if (n > 0x1000000u || HEAP_TOP - PERM_LOW < need)
        return SL_E_ROOM;
    char *text = fw_halloc(n + 1u);
    for (unsigned i = 0; i < FIL_BYTES / 4; i++)
        fil[i] = 0;
    int r = fw_f_open(fil, path, 1) || fw_f_lseek(fil, p->off - skip) ? SL_E_CARD : SL_OK;
    /* through stock's own buffer: the SD's DMA fills it, whole sectors straight to where FatFs is asked to put them, and
       its address has no two low bits (IDMABASE0). So every read starts on a sector, at the buffer's first byte */
    while (r == SL_OK && done < n) {
        uint32_t c = *(const uint32_t *)(DISK + 0x2b4) & ~0x1ffu;
        if (c > n - done + skip)
            c = n - done + skip;
        fw_wdg(WDG);
        if (fw_f_read(fil, buf, c, &got) || got != c)
            r = SL_E_CARD;
        for (uint32_t i = skip; r == SL_OK && i < c; i++)
            text[done + i - skip] = (char)buf[i];
        done += c - skip;
        skip = 0;
    }
    fw_f_close(fil);
    text[n] = 0;
    if (r == SL_OK) {
        uint64_t doc[0x170 / 8];
        int layer = 0, sub = -1, row = 0, col = 0;
        r = SL_E_BAD;
        fw_wdg(WDG);
        fw_doc(doc, 1, 0);
        void *el = fw_doc_parse(doc, text, n) ? 0 : fw_child(doc, S_CELL), *a;
        if (el) {
            const char *type = fw_attr_str(el, S_TYPE, 0);
            if ((a = fw_attr(el, S_LAYER)))
                fw_attr_int(a, &layer);
            if ((a = fw_attr(el, S_SEQSUB)))
                fw_attr_int(a, &sub);
            if (grid && (a = fw_attr(el, S_ROW)))
                fw_attr_int(a, &row);
            if (grid && (a = fw_attr(el, S_COLUMN)))
                fw_attr_int(a, &col);
            if (type && same(type, "noteseq") && layer == 1 && (unsigned)sub < 4u && (unsigned)row < 4u && (unsigned)col < 4u
                && !(seen[row * 4 + col] >> sub & 1u)) {
                uint8_t *s = BLOCK_SEQ(block, (unsigned)row, (unsigned)col) + (unsigned)sub * LAYER;
                seen[row * 4 + col] |= (uint8_t)(1u << sub);
                fw_cell_read(el, s);
                if (notes_of(s) == p->ev && sound(s, (unsigned)sub))
                    r = SL_OK;
            }
        }
        fw_doc_end(doc);
    }
    fw_hfree(text);
    return r;
}

/* every sequence of the block empty, as stock's loader starts: its notes' pool holds the last project's */
void sf_block_empty(uint8_t *block)
{
    static const uint8_t type = 0x47;
    for (unsigned i = 0; i < 4u * 5u * 4u; i++)
        fw_list_clear(block + 0x3c0u + i * LAYER + 0x18u);
    fw_list_clear(block + 0x1820u);
    fw_pool_init(block + 0x723cu);
    for (unsigned i = 0; i < 4u * 5u * 4u; i++)
        fw_cell_reset(block + 0x3c0u + i * LAYER, &type);
}

int sf_read(const char *path, struct sl_res *res)
{
    struct sf *f = sf();
    (void)res;
    uint8_t *block = *(uint8_t *const *)(DISK + 0x2bc);
    if (!f || !block)
        return SL_E_ROOM;
    unsigned k = f->rd;
    int r;
    if (!k) {
        r = look(f, path);
        if (r == SL_OK) {
            sf_block_empty(block);
            f->subs = 0;
        }
    } else
        r = sf_read_cell(path, &f->piece[k - 1u], block, &f->subs, 0);
    f->rd = r == SL_OK && k < 4u ? (uint8_t)(k + 1u) : 0;
    return f->rd ? SL_WAIT : r;
}

/* ---- the engine's side */
uint8_t *sf_engine(unsigned id)
{
    uint32_t want = (id & 0xfu) | (id >> 4 & 0xfu) << 8 | 0x10000u;
    for (uint32_t *o = *(uint32_t **)(ENG + 0xfc08u); o; o = (uint32_t *)o[4])
        if (o[SEQ_ID / 4] == want)
            return (uint8_t *)o;
    return 0;
}

static uint32_t eng_id(const struct sf *f) { return *(const uint32_t *)(f->seq + SEQ_ID); }

/* a sequence's settings as the engine keeps them (what FUN_080985a0's messages come to, test_seqfile.py) */
static const uint16_t quant960[13] = {7680, 3840, 1920, 1280, 960, 640, 480, 320, 240, 160, 120, 80, 60};
void sf_settings(struct seqset *s, const uint8_t *l0)
{
    s->mode = (uint8_t)fw_get(l0, P_MODE);
    s->act = (uint8_t)fw_get(l0, P_ACTIVE) & 3u;         /* (stock's list goes to 4: its engine plays the first one then) */
    s->pad = (uint8_t)fw_get(l0, P_PAD);
    s->out = (uint8_t)fw_get(l0, P_OUT);
    s->chan = (uint8_t)fw_get(l0, P_CHAN);
    s->stepmode = fw_get(l0, P_STEPMODE) != 0;
    uint32_t q = fw_get(l0, P_QUANT);
    s->quant = q < 13u ? quant960[q] : 3840;
}
static uint8_t chan_of(const struct seqset *s) { return is_midi(s) ? s->chan : (uint8_t)(s->out - 1u); }

int sf_engine_has(const struct seqset *s, const uint8_t *q)
{
    return q[SEQ_PADS] == !is_midi(s) && q[SEQ_KEYS] == (s->mode == 1u) && (s->pad > 15u || *(const uint32_t *)(q + SEQ_PAD) == s->pad)
        && q[SEQ_MIDI] == (is_midi(s) || s->out) && q[SEQ_KEYSOUT] == is_midi(s) && q[SEQ_CHAN] == chan_of(s);
}

/* every setting of the cell by stock's own messages (FUN_080985a0's, layer 0, without the play state and the pattern) */
void sf_post_settings(uint32_t id, const uint8_t *l0)
{
    const uint32_t *en = *(const uint32_t *const *)(l0 + 4);
    uint32_t n = *(const uint16_t *)(l0 + 0x0a);
    for (uint32_t i = 0; i < n && (en[2u * i] & 0xffffu); i++) {
        uint32_t p = en[2u * i] & 0xffffu;
        if (p != P_PLAYS && p != P_ACTIVE)
            fw_param(ENGINE, id, p, en[2u * i + 1u], 0, 0);
    }
    fw_param(ENGINE, id, P_KEYS, fw_get(l0, P_MODE) == 1u, 0, 0);
}

/* ticks -> samples through the Groove, as groove.c's groove_t2s (bank 1) puts stock's own next step */
static int32_t share(int32_t x, int32_t num, int32_t den) { return (x * num + den / 2) / den; }
void sf_tick_pos(int64_t *out, uint8_t *clock, int64_t t)
{
    static const struct { int32_t window, tick, max; } grid[4] = {{0, 0, 0}, {480, 10, 360}, {480, 20, 360}, {960, 40, 680}};
    uint32_t g = fw_get(APP + 0x8c90u, P_GROOVE);
    if (g - 1u > 2u || t < 0 || t >= 0x3fffffff) {
        fw_tick_pos(out, clock, &t);
        return;
    }
    int32_t w = grid[g].window, h = w / 2, tk = grid[g].tick, d = (int32_t)(*(const float *)(clock + 0x148) * (float)(w / tk) + 0.5f) * tk;
    d = d < h ? h : d > grid[g].max ? grid[g].max : d;
    int32_t u = (int32_t)t % w, from = (int32_t)t - u;
    int64_t real = u <= h ? from + share(u, d, h) : from + d + share(u - h, w - d, w - h);
    fw_raw_pos(out, clock + 8, &real);
}

/* the multiple of `by` nearest to t, as stock's caller rounds */
static int64_t nearest(int64_t t, int64_t by)
{
    if (by <= 0)
        return t;
    int64_t lo = fw_div(t, by) * by;
    return t - lo < lo + by - t ? lo : lo + by;
}

/* the loop start the new one begins with, now: the old one's, when that is where its loop began. After a pattern change
   inside a long step it isn't: stock had put it on a line of that pattern's own Step Len, bars away, and here goes the
   line of the new one's nearest to now, as at a pattern change (0x0805e01e..0x0805e0ba). slack: how many samples from
   its loop start now may be */
static void loop_start(uint8_t *seq, uint8_t *clock, int32_t a, int32_t slack)
{
    struct pat *p = PLAYING(seq);
    int64_t at, sl = 0;
    sf_tick_pos(&at, clock, p->base);
    at -= *(const int64_t *)clock + a;
    if (at >= -slack && at <= slack)
        return;
    fw_step_ticks(&sl, seq);
    fw_now_ticks(&at, clock, a);
    p->base = nearest(at, sl);
}

/* the step the new one is in and its next step's time, as stock's caller works them out at a boundary (0x0805dca8..
   0x0805de60), its loop having begun at `base`. pos: now, in samples */
void sf_next_step(uint8_t *seq, uint8_t *clock, int64_t pos)
{
    const struct pat *p = PLAYING(seq);
    int64_t sl = 0, q = *(const int64_t *)(seq + SEQ_QUANT), at;
    fw_step_ticks(&sl, seq);
    int32_t n = (int32_t)((float)(int32_t)p->count + fw_mod_now(seq + SEQ_M_COUNT) * 512.0f), step = 0;
    n = n > 512 ? 512 : n < 1 ? 1 : n;
    int64_t t = nearest(p->base, sl);
    for (;; step++) {
        t += sl;
        if (step + 1 >= n && q > 0) {
            int64_t lo = fw_div(t, q) * q;
            t = lo == t ? t : lo + q;
        }
        sf_tick_pos(&at, clock, t);
        if (at > pos || step + 1 >= n)
            break;
    }
    *(int32_t *)(seq + SEQ_STEP) = step;
    *(int64_t *)(seq + SEQ_NEXT) = at;
}

/* the pattern states 0..3 <-> 4..7, no CC on it, `act` plays. The audio task, or the GUI task in a critical section.
   -> the number of the pattern that played */
unsigned sf_swap(uint8_t *seq, unsigned act)
{
    struct pat *p = PATS(seq), *n = &p[act];
    int64_t base = PLAYING(seq)->base;
    unsigned was = PLAYING(seq)->num;
    for (unsigned k = 0; k < 4; k++) {
        struct four { uint32_t w[4]; } *x = (struct four *)&p[k], *y = (struct four *)&p[k + 4u];
        for (unsigned w = 0; w < 3; w++) {                /* all but the times and the number */
            struct four t = x[w];
            x[w] = y[w];
            y[w] = t;
        }
        p[k].list[2] = 0;
        p[k].at = -1;
        p[k].base = 0;
    }
    n->base = base;                                       /* the same loop start */
    PLAYING(seq) = n;
    *(uint32_t *)(seq + SEQ_NEXTPAT) = 0;
    fw_mods_zero(seq + SEQ_M_COUNT);
    fw_mods_zero(seq + SEQ_M_LEN);
    fw_mods_zero(seq + SEQ_M_X);
    return was;
}

static void exchange(struct sf *f, uint8_t *seq)
{
    f->was = (uint8_t)sf_swap(seq, f->s.act);
    f->arm = 0;
    f->swap_wp = Q_PARAM_WR;
}

/* its settings, straight into the engine's object */
void sf_put(uint8_t *seq, const struct seqset *s)
{
    seq[SEQ_PADS] = !is_midi(s);
    seq[SEQ_NEWMODE] = 1;
    seq[SEQ_KEYS] = s->mode == 1u;
    if (s->pad < 16u)
        *(uint32_t *)(seq + SEQ_PAD) = s->pad;
    seq[SEQ_MIDI] = is_midi(s) || s->out;
    seq[SEQ_KEYSOUT] = is_midi(s);
    seq[SEQ_CHAN] = chan_of(s);
    seq[SEQ_STEPMODE] = s->stepmode;
    *(int64_t *)(seq + SEQ_QUANT) = s->quant;
    uint32_t id = *(const uint32_t *)(seq + SEQ_ID);
    stepmod_mark((uint32_t *)(j3_block_b2() + J3_STEPMOD), (id >> 6 | id) & 15u, s->mode);
}

/* a CC slot on Step Len or Step Count moves the knob itself (ccabs.c), no source is bound there */
static int moves_knob(const struct mod *m)
{
    return (m->dest == P_LEN || m->dest == P_COUNT) && cca_running();
}

/* GUI, before its settings go to the engine (l0: its first pattern, s: the one that plays): those knobs where their controllers are, as ccabs.c will put them the frame
   after the exchange: its first steps have them already */
void sf_by_cc(const uint8_t *l0, uint8_t *s)
{
    int eu = !fw_get(l0, P_MODE) && (fw_get(l0, P_EUCLID) & 0xffu);
    const struct mod *m = mods(s);
    for (uint32_t i = 0; i < *mods_n(s); i++) {
        int v = moves_knob(&m[i]) ? cca_seq_at(m[i].dest, m[i].src, (int32_t)m[i].amount, eu) : -1;
        if (v >= 0)
            fw_set(s, m[i].dest, (uint32_t)v);
    }
}

/* the new pattern's CC records, bound as the engine's message 0x3a binds them: from its first step on (the app's own
   messages come a frame later and say the same) */
void sf_bind(uint8_t *s, uint8_t *seq)
{
    const struct mod *m = mods(s);
    for (uint32_t i = 0; i < *mods_n(s); i++)
        if ((m[i].src & 0x8000u) && !moves_knob(&m[i])) {
            uint32_t w[6] = {0x3a, 0, *(const uint32_t *)(seq + SEQ_ID), m[i].dest, m[i].slot, m[i].src | m[i].amount << 16};
            fw_mod_bind(ENG, w);
        }
}

static void to_app(uint8_t *seq, uint32_t e, int32_t a, uint32_t what, uint32_t num)
{
    uint32_t w[6] = {what, (uint32_t)a, *(const uint32_t *)(seq + SEQ_ID), num, seq[SEQ_QUIET], 0};
    fw_to_app(e + Q_APP, w);
}

/* stock's own, asked only when a key is held: its look at the 127 of them takes 600 instructions */
void sf_keys_off(uint8_t *seq, uint32_t e)
{
    const uint32_t *k = (const uint32_t *)(seq + SEQ_HELD);
    uint32_t any = k[31] & 0xffffffu;                     /* (the last byte is SEQ_QUIET) */
    for (unsigned i = 0; i < 28; i += 4)
        any |= k[i] | k[i + 1] | k[i + 2] | k[i + 3];
    if (any | k[28] | k[29] | k[30])
        fw_keys_off(seq, e);
}

/* audio task, ratchet_play.c rt_play_b2: a player call of length 0 with the step at 0. e: the engine's event side */
void sf_wrap(uint8_t *seq, const void *clock, int32_t a, uint32_t e)
{
    struct sf *f = sf();
    if (!f || !f->arm)
        return;
    if (f->arm != seq) {
        if (f->arm == SF_ALL)
            sg_wrap(seq, clock, a, e);                    /* seqgrp.c: the 16 of them at a bar */
        return;
    }
    const struct pat *c = *(struct pat *const *)(seq + SEQ_NEXTPAT);
    if (c && c->at != -1 && (int32_t)((uint32_t)c->at - *(const uint32_t *)clock - (uint32_t)a) < 128 - a)
        return;                                           /* stock changes the pattern right after this call */
    struct pat *was = PLAYING(seq);
    int other = was->num != f->s.act && !seq[SEQ_QUIET];
    if (other)
        fw_pat_stop(seq, a, e);
    fw_release(seq, a, e, 0);
    if (!sf_engine_has(&f->s, seq))
        sf_keys_off(seq, e);                              /* keys held on it live: their note-offs would go elsewhere */
    rt_drop(seq);
    exchange(f, seq);
    sf_put(seq, &f->s);
    sf_bind(set(f->h, SET_LOAD, f->s.act), seq);
    loop_start(seq, (uint8_t *)(uint32_t)clock, a, 256);
    sf_next_step(seq, (uint8_t *)(uint32_t)clock, *(const int64_t *)clock + a);
    if (other)
        fw_pat_start(seq, a, e);
    to_app(seq, e, a, 0x69, f->s.act);                      /* the pattern that plays, as a pattern change tells it */
    if (other)
        to_app(seq, e, a, 0x4e, f->s.act);
    DMB();
    f->st = SWAPPED;
}

/* ---- the GUI task's side */
static int clock_runs(void) { return ENG[0x38] != 0; }
static int runs(const uint8_t *seq) { return clock_runs() && *(const volatile uint8_t *)(seq + SEQ_RUNS); }
static int heard(const uint8_t *seq) { return seq[SEQ_ON] && !seq[SEQ_SONG] && !*(const volatile uint8_t *)(seq + SEQ_MUTED); }

/* the app's side: UNDO, the cell, the screen. was: the pattern the old one plays (4: as the cell says) */
static void commit_app(struct sf *f, unsigned was)
{
    struct hold *h = f->h;
    uint8_t *l0 = sf_cell(f->cell, 0);
    uint32_t plays = fw_get(l0, P_PLAYS);                 /* it keeps its own play state */
    if (!f->undo) {
        for (unsigned l = 0; l < 4; l++) {
            uint8_t *c = sf_cell(f->cell, l);
            sf_copy(APP_UNDO + l * LAYER, c);
            h->undo_n[l] = sf_copy_mods(h->undo[l], mods(c), *mods_n(c));
        }
        if (was < 4u)
            fw_set(APP_UNDO, P_ACTIVE, was);              /* (the engine has told the cell the new one's already) */
        UNDO_ID = f->cell;
        UNDO_MARK = MARK_OURS;
        if (!(RCC_AHB4ENR & BKPRAMEN)) {
            RCC_AHB4ENR |= BKPRAMEN;
            (void)RCC_AHB4ENR;
        }
        SEQMODE_TAG = 0;                                  /* UNDO no longer holds what a mode switch cleared */
    }
    for (unsigned l = 0; l < 4; l++)
        sf_copy_all(sf_cell(f->cell, l), set(h, SET_LOAD, l));
    fw_set(l0, P_PLAYS, plays);
    struct msg m = {0x66, 0, TAG, f->cell, 0, 0, 0, 0};
    fw_gui_post(APP + 0x30, &m);
    APP[APP_CHANGED] = 1;
    SONG_LATER();
    f->shown = 1;
}

/* the settings' queue: no CC on it */
void sf_unbind(uint32_t id)
{
    for (uint32_t k = 0; k < 9; k++) {
        uint32_t w[6] = {0x3a, 0, id, P_LEN + k / 3u, k % 3u, 0};
        fw_message(ENG, w);
    }
}

/* after the exchange: what is left of the app's side, the engine's old notes away */
static void commit(struct sf *f)
{
    if (!f->shown)
        commit_app(f, f->was);
    struct ref r = {REF_VT, f->cell, 0};
    uint32_t id = eng_id(f);
    uint8_t *l0 = sf_cell(f->cell, 0);
    sm_mode_b2(l0, fw_get(l0, P_MODE));
    if (Q_PARAM_WR != f->swap_wp)                         /* a setting was sent in between, a CC record perhaps */
        sf_unbind(id);
    cca_seq_new((f->cell >> 4 & 3u) * 4u + (f->cell & 3u));
    fw_mods_send(APP, &r);
    for (unsigned l = 0; l < 4; l++)
        fw_ev_del(ENGINE, id, 0, l + 4u);
    f->wp = Q_PARAM_WR;
    f->we = Q_EV_WR;
    f->emptied = 0;
    f->st = CLEAN;
}

/* the exchange has been made */
static void landed(struct sf *f)
{
    f->res = SL_OK;
    if (f->drop == 3) {
        f->shown = 1;                                     /* the cell is the new project's, and it stays */
        f->res = SL_E_BUSY;
    }
    commit(f);
}

/* everything posted has been taken, and the block it was taken in has ended */
static int drained(struct sf *f)
{
    if (!f->emptied) {
        if ((int32_t)(Q_PARAM_RD - f->wp) < 0 || (int32_t)(Q_EV_RD - f->we) < 0)
            return 0;
        f->emptied = 1;
        f->mark = BLOCKS;
        return 0;
    }
    return BLOCKS - f->mark >= 2u;
}

/* room for the new notes beside the old ones, everywhere they go (stock drops a note past 16,384 without a word) */
static int room_for(unsigned id, uint8_t *from)
{
    uint32_t n = 0, old = 0;
    for (unsigned l = 0; l < 4; l++) {
        n += notes_of(from + l * LAYER);
        old += notes_of(sf_cell(id, l));
    }
    return ENG_POOL[1] + n + 512u <= POOL_MAX && APP_POOL[1] - old + n + 512u <= POOL_MAX
        && *(const uint32_t *)(UI_POOL + 4) + n + 2u * NOTES <= POOL_MAX;
}

/* 4 stores -> SET_LOAD, their notes numbered anew. m: their CC records, 0 = the stores' own */
static void keep(struct sf *f, uint8_t *from, struct mod (*m)[MODS], const uint32_t *mn)
{
    for (unsigned l = 0; l < 4; l++) {
        uint8_t *to = set(f->h, SET_LOAD, l);
        sf_copy_all(to, from + l * LAYER);
        if (m)
            *mods_n(to) = (uint16_t)sf_copy_mods(mods(to), m[l], mn[l]);
        fw_renum(to + 0x18, NOTE_IDS, 1);
    }
}

/* SET_LOAD's sequence begins its way into cell `id` */
static void start(struct sf *f, unsigned id, int undo)
{
    struct pat *p;
    f->want = 0;
    f->cell = (uint16_t)id;
    f->undo = (uint8_t)undo;
    f->shown = 0;
    f->drop = 0;
    f->seq = sf_engine(id);
    if (!f->seq) {                                        /* (all 16 are there from the boot on) */
        f->res = SL_E_BUSY;
        f->st = IDLE;
        return;
    }
    sf_settings(&f->s, set(f->h, SET_LOAD, 0));
    sf_by_cc(set(f->h, SET_LOAD, 0), set(f->h, SET_LOAD, f->s.act));
    p = PATS(f->seq) + 4;
    for (unsigned l = 0; l < 4; l++) {
        f->num[l] = p[l].num;
        p[l].list[0] = f->spare[l];
        p[l].list[1] = p[l].list[2] = p[l].list[3] = 0;
        p[l].list[4] = (uint32_t)ENG_POOL;
        p[l].num = (uint16_t)(l + 4u);                    /* a setting's message finds its pattern by it */
    }
    DMB();
    f->layer = 0;
    f->item = 0;
    f->muted = 0;
    f->st = FILL;
    if (!runs(f->seq))
        commit_app(f, 4);
}

/* the audio task looks through the whole list for each note it is given (its id): at most this many looks a frame */
#define LOOKS 2048u
/* the next queue's worth: a pattern's Step Len, Step Count and duty, then its notes. 1 = all of it is posted */
static int fill(struct sf *f)
{
    static const uint8_t own[3] = {P_LEN, P_COUNT, P_DUTY};
    uint32_t id = eng_id(f), looks = 0;
    for (; f->layer < 4u; f->layer++, f->item = 0) {
        uint8_t *s = set(f->h, SET_LOAD, f->layer);
        event_t ev;
        for (;; f->item++) {
            if (f->item < 3u) {
                if (Q_PARAM_WR - Q_PARAM_RD >= Q_ROOM)
                    return 0;
                fw_param(ENGINE, id, own[f->item], fw_get(s, own[f->item]), 0, f->layer + 4u);
                continue;
            }
            if (!fw_ev_get(s + 0x18, f->item - 3u, &ev))
                break;
            if (Q_EV_WR - Q_EV_RD >= Q_ROOM || (looks += f->item) > LOOKS)
                return 0;
            fw_ev_set(ENGINE, id, &ev, 0, f->layer + 4u);
        }
    }
    return 1;
}

/* the exchange waits: does this task have to do it, and now? */
static void armed(struct sf *f)
{
    uint8_t *seq = f->seq;
    if (Q_PARAM_WR - Q_PARAM_RD > SETTINGS_ROOM)
        return;                                           /* (its messages must not wait inside the critical section) */
    fw_crit_in();
    int now = 0;
    if (f->st == ARMED) {
        struct pat *p = PLAYING(seq);
        if (!runs(seq))
            now = 1;
        else if (heard(seq))
            f->muted = 0;                                 /* sf_wrap does it */
        else {
            if (f->muted && (f->muted != p || f->base != p->base))
                now = 2;                                  /* its loop came round since the last frame */
            f->muted = p;
            f->base = p->base;
        }
        if (now) {
            exchange(f, seq);
            sf_post_settings(eng_id(f), set(f->h, SET_LOAD, 0));
            f->swap_wp = Q_PARAM_WR;
            if (now == 2) {
                *(int64_t *)(seq + SEQ_QUANT) = f->s.quant;
                loop_start(seq, ENG, 0, 24000);           /* (half a second: a frame is never that late) */
                sf_next_step(seq, ENG, *(const int64_t *)ENG);
            }
            f->st = SWAPPED;
        }
    }
    fw_crit_out();
}

static uint32_t mark_before(const struct sf *f)
{
    return f->was_ours == 1u ? MARK_OURS : f->was_ours == 2u ? MARK_GONE : f->was_ours ? MARK_NONE : 0;
}

/* the load that waits is taken back */
static void give_up(struct sf *f)
{
    fw_crit_in();
    int ours = f->st != SWAPPED;                          /* (the audio task was faster: it is done, then) */
    if (ours) {
        f->arm = 0;
        f->st = CLEAN;
    }
    fw_crit_out();
    if (!ours)
        return;
    f->res = f->drop == 2 ? SL_OK : SL_E_BUSY;
    if (UNDO_MARK == MARK_WAIT)
        UNDO_MARK = mark_before(f);
    for (unsigned l = 0; l < 4; l++)
        fw_ev_del(ENGINE, eng_id(f), 0, l + 4u);
    f->wp = Q_PARAM_WR;
    f->we = Q_EV_WR;
    f->emptied = 0;
}

static int32_t find(const void *list, uint32_t id)
{
    event_t ev;
    for (uint32_t i = 0; fw_ev_get(list, i, &ev); i++)
        if (ev.w[3] == id)
            return (int32_t)i;
    return -1;
}

static int equal(const event_t *a, const event_t *b)
{
    for (unsigned i = 0; i < 6; i++)
        if (a->w[i] != b->w[i])
            return 0;
    return 1;
}

/* the engine's side against the cell's, once its queues are empty: what an edit of the old one, sent in the frame of
   the exchange (or while a cell that did not run was on its way), left in the new one goes, what it changed comes back.
   Nothing to do as a rule: one look at every note */
void sf_compare(uint8_t *seq, unsigned cell, struct seqset *s)
{
    uint32_t id = *(const uint32_t *)(seq + SEQ_ID);
    struct pat *p = PATS(seq);
    uint8_t *l0 = sf_cell(cell, 0);
    for (unsigned l = 0; l < 4; l++, p++) {
        uint8_t *c = sf_cell(cell, l);
        uint32_t len = fw_get(c, P_LEN), count = fw_get(c, P_COUNT), duty = fw_get(c, P_DUTY);
        if (p->len != len)
            fw_param(ENGINE, id, P_LEN, len, 0, l);
        if (p->count != count)
            fw_param(ENGINE, id, P_COUNT, count, 0, l);
        if (p->gate != (float)(int32_t)duty / 1000.0f)
            fw_param(ENGINE, id, P_DUTY, duty, 0, l);
        event_t a, b;
        uint32_t i = 0;
        while (fw_ev_get(c + 0x18, i, &a) && fw_ev_get(p->list, i, &b) && equal(&a, &b))
            i++;
        if (i == notes_of(c) && i == p->list[1])
            continue;
        for (uint32_t k = i; fw_ev_get(p->list, k, &b); k++) {
            int32_t at = find(c + 0x18, b.w[3]);
            if (at < 0 || !fw_ev_get(c + 0x18, (uint32_t)at, &a) || !equal(&a, &b))
                fw_ev_del(ENGINE, id, b.w[3], l);
        }
        for (uint32_t k = i; fw_ev_get(c + 0x18, k, &a); k++) {
            int32_t at = find(p->list, a.w[3]);
            if (at < 0 || !fw_ev_get(p->list, (uint32_t)at, &b) || !equal(&a, &b))
                fw_ev_set(ENGINE, id, &a, 0, l);
        }
    }
    sf_settings(s, l0);
    if (!sf_engine_has(s, seq) || seq[SEQ_STEPMODE] != s->stepmode || *(int64_t *)(seq + SEQ_QUANT) != s->quant)
        sf_post_settings(id, l0);
    fw_crit_in();                                         /* (a late answer about the old one's pattern) */
    uint32_t num = PLAYING(seq)->num;
    int waits = *(uint32_t *)(seq + SEQ_NEXTPAT) || Q_PARAM_WR != Q_PARAM_RD;
    fw_crit_out();
    if (!waits && num < 4u && num != s->act)
        fw_set(l0, P_ACTIVE, num);
}

/* GUI, each frame while st is not IDLE (saveload.c sl_frame) */
void sf_tick(void)
{
    struct sf *f = sf();
    if (!f || f->st == IDLE)
        return;
    f->sent = 0;
    if (f->drop && f->st <= ARMED)
        give_up(f);
    if (f->st == FILL && fill(f)) {
        f->wp = Q_PARAM_WR;
        f->we = Q_EV_WR;
        f->emptied = 0;
        f->st = SENT;
    }
    if (f->st == SENT && drained(f)) {
        f->st = ARMED;
        DMB();
        f->arm = f->seq;
    }
    if (f->st == ARMED)
        armed(f);
    if (f->st == SWAPPED) {
        landed(f);
        return;
    }
    if (f->st != CLEAN || !drained(f))
        return;
    struct pat *p = PATS(f->seq) + 4;
    for (unsigned l = 0; l < 4; l++) {
        f->spare[l] = p[l].list[0];
        p[l].list[0] = p[l].list[1] = p[l].list[2] = 0;
        p[l].num = f->num[l];
    }
    sf_compare(f->seq, f->cell, &f->s);
    if (f->drop == 1 || f->drop == 3) {
        if (f->want)
            f->res = SL_E_BUSY;
        f->want = f->again = 0;
    }
    if (f->want)
        start(f, f->next, f->want_undo);
    else {
        f->st = IDLE;
        if (f->again) {
            f->again = 0;
            sf_undo();
        }
    }
}

/* GUI, sl_load before the file is asked for: may one be loaded now? */
int sf_open(void)
{
    struct sf *f = sf();
    if (!f || (f->st != IDLE && f->st <= ARMED) || f->want || sg_stands())
        return SL_E_BUSY;                                 /* (UNDO's exchange waits too) */
    return take(f);
}

/* SET_LOAD holds the next one: now, or when the last one has cleaned up */
static int go(struct sf *f, unsigned id, int undo)
{
    if (f->st == IDLE) {
        start(f, id, undo);
        return f->st == IDLE ? f->res : SL_WAIT;
    }
    f->next = (uint16_t)id;
    f->want_undo = (uint8_t)undo;
    f->want = 1;
    return SL_WAIT;
}

int sf_begin(unsigned id)
{
    struct sf *f = sf();
    uint8_t *from = *(uint8_t *const *)(DISK + 0x2bc) + 0x3c0u;
    if (!f || !f->h || !is_seq(id) || (f->st != IDLE && f->st <= ARMED) || f->want || sg_stands())
        return SL_E_BUSY;
    sg_forget();                                          /* a .seqgrp's UNDO: this one's takes its place */
    if (f->st == SWAPPED)
        landed(f);
    if (!room_for(id, from))
        return SL_E_ROOM;
    keep(f, from, 0, 0);
    f->was_ours = UNDO_MARK == MARK_OURS ? 1 : UNDO_MARK == MARK_GONE ? 2 : UNDO_MARK == MARK_NONE ? 3 : 0;
    UNDO_MARK = MARK_WAIT;
    f->again = 0;
    return go(f, id, 0);
}

int sf_frame(void)
{
    const struct sf *f = sf();
    return !f ? SL_E_BUSY : f->st != IDLE ? SL_WAIT : f->res;
}

/* GUI, seqclip_b2.c: the grid's UNDO, before stock's. 1 = ours: what the last .seq load replaced comes back at the loop's
   start, or the load that waits is taken back; 0 = stock's UNDO, as ever */
int sf_undo(void)
{
    struct sf *f = sf();
    if (!f || !f->h)
        return 0;
    if (f->st == SWAPPED)
        landed(f);
    uint32_t m = UNDO_MARK;
    if (m == MARK_WAIT) {
        if (f->st != IDLE && f->st <= ARMED && !f->undo) {
            f->drop = 2;
            return 1;
        }
        if (f->want && !f->want_undo) {
            f->want = 0;
            UNDO_MARK = mark_before(f);
            return 1;
        }
        return 0;
    }
    if (m != MARK_OURS || !is_seq(UNDO_ID) || sl_big())
        return 0;
    if (sg_stands())
        return 1;                                         /* (the grid's own exchange needs a moment more) */
    sg_forget();
    if (f->st != IDLE && f->st != CLEAN) {
        if (!f->undo)
            f->again = 1;                                 /* it has just landed: right after it */
        return 1;
    }
    if (f->want)
        return 1;
    if (!room_for(UNDO_ID, APP_UNDO))
        return 0;
    keep(f, APP_UNDO, f->h->undo, f->h->undo_n);
    go(f, UNDO_ID, 1);
    return 1;
}

/* disk task: a project load, Pack or Clean is next */
int sf_cancel(void)
{
    struct sf *f = sf();
    if (!f || f->st == IDLE)
        return 0;
    f->drop = 1;
    return 1;
}

/* stock's UNDO copy: does it hold what the grid can take back? FUN_080988d4 never asks (its fault: boot leaves an empty
   sequence 1 there, a project load leaves the old project's, a change of Step Mode uses the four stores as its scratch and
   leaves the id that was there). MARK_NONE says no: seqclip_b2.c then does nothing. Every copy into the stores clears the
   mark (FUN_08063cc0) */
static void undo_checked(unsigned q)
{
    uint8_t *j = j3_block_b2(), *n = j + J3_SENT;
    if (!j)
        return;
    /* (0,0) (1,0) (2,0) (3,0) (0,1) ..: the order of FUN_0809cb4c alone, the end of a project load and of New */
    *n = q == ((*n & 3u) << 2 | *n >> 2) ? (uint8_t)(*n + 1u) : !q;
    if (*n == 16u) {
        *n = 0;
        UNDO_MARK = MARK_NONE;
        sl_new_project();
    }
}

/* GUI, the app's change of Step Mode before the setting itself (FUN_08098728: bl @0x080a02aa, its only caller;
   rename_thunk.S). The stores then hold this sequence with its new notes and its old Step Mode, UNDO's id is whose it was */
void step_set_b2(uint8_t *app, const struct ref *r, int on)
{
    uint32_t was = UNDO_MARK;
    UNDO_MARK = MARK_NONE;
    ((void (*)(uint8_t *, const struct ref *, int))FN(0x08098728))(app, r, on);
    if (UNDO_MARK == MARK_NONE) {                         /* it was so already: nothing was touched */
        UNDO_MARK = was;
        return;
    }
    if (APP[APP_REC] == 1 && *(const uint16_t *)(APP + APP_SEQ) == r->id) {
        /* it records: stock took its copy when it was chosen, takes none when the first note comes, and this is that copy now */
        fw_set(APP_UNDO, P_STEPMODE, (uint32_t)on);
        UNDO_ID = r->id;
        return;
    }
    UNDO_ID = 0xffff;                                     /* (nobody's: seqmode.c restores from it too) */
    UNDO_MARK = MARK_NONE;
}

/* GUI, stepmod.c sm_mode_b2: sequence q (row x 4 + column) goes to the engine. All 16 in one go is a new project */
void sf_sent(unsigned q)
{
    undo_checked(q);
    struct sf *f = sf();
    if (!f)
        return;
    sg_sent(q);
    if (f->st == IDLE)
        return;
    if (!q)
        f->sent = 1;
    else if (q == 15u && f->sent)
        f->drop = 3;
}

int sf_waiting(unsigned id)
{
    const struct sf *f = sf();
    if (!f || f->st == IDLE)
        return 0;
    return (f->st <= ARMED && !f->shown && !f->drop && f->cell == id) || (f->want && f->next == id);
}

/* a .seq, or its UNDO, is on its way */
int sf_stands(void)
{
    const struct sf *f = sf();
    return f && (f->st != IDLE || f->want);
}

/* audio task: this block's loop starts are the grid's (seqgrp.c), or no longer */
void sf_arm_all(uint8_t *sl, int on)
{
    ((struct sf *)(sl + SL_SEQ))->arm = on ? SF_ALL : 0;
}
