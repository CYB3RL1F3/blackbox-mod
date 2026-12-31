/*
 * CYBER2.10: the whole Sequence Grid as a .seqgrp file (saveload.h): its 16 sequences x 4 pattern <cell>s, each exactly
 * as a project and a .seq hold it (fragxml.c), and the exchange of a grid that plays by another one, all sequences on
 * one sample. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, leaf code: stock at fixed addresses, no bank-1
 * mod code, no memset / memcpy. What one sequence needs is seqfile.c's (seqfile.h); this file is about the 16 together.
 *
 * SAVE. sg_snap copies the 64 cells into the sequences of stock's load block (a project's own form) in the GUI task, the
 * only one that edits them, so the file is the grid of one moment whatever is edited while it is written. sg_write (disk
 * task) prints that copy. Nobody else has that part of the block meanwhile: a project load, Pack or Clean is behind this
 * command in the queue, a .seq / .seqgrp is read in the same phase of saveload.c, a .clip uses the pads' part only.
 *
 * READ (sg_read, disk task, the Wavetable's hold on). First the whole file is looked through, a buffer a pass: 64
 * <cell>s, no more, no less, everything closed, the notes counted. Then one <cell> a pass goes through stock's reader into
 * its place in the load block, checked as a .seq's (seqfile.c sf_read_cell): the heap holds one pattern at a time. The
 * project is not touched before all 64 are good.
 *
 * THE EXCHANGE. An engine sequence has 32 pattern states and stock plays the first 4. sg_begin puts the new notes into the
 * states 4..7 of all 16 at once: straight into the engine's note pool, FILL_NOTES at a time between two critical sections
 * (the audio task is the only other hand in it; by messages, as a .seq's, a full grid would take seconds). They carry
 * the ids the app's notes will have. Then the states 0..3 and 4..7 change places, with the settings:
 *   not running, muted, song mode   at once, the GUI task in a critical section (sg_tick's first look). A muted one that
 *                    runs starts there, silent; at the bar it starts again with the others, so all are in step
 *   sounding         at the next bar. The audio task asks one word a block (seqsrc.c: SL_BARS, its bit SG_DOOR) and only
 *                    while a grid waits: sg_bar works out the bar's sample, and in the block that holds it puts every
 *                    running sequence's next step there, as the last step of its loop. So stock's own code comes round
 *                    to step 0 on that sample in all of them, whatever their lengths, and calls the player with length 0,
 *                    which is where a .seq's exchange is too (seqfile.c sf_wrap -> sg_wrap). Until that sample the old
 *                    ones play, to the note
 * What the audio task does there was made ready before: the settings are in the form of the engine's fields, the notes in
 * place; it moves 12 words a pattern, ends what sounds and works out the next step.
 * The next GUI frame puts the app's side in place (land): the cell gets the settings and the engine's own notes. Then, in
 * the frames after, what a load tells the rest: the CC records, the MOD mask, and one look at the engine's lists against
 * the cells' (sf_compare: an edit of the old grid sent in that very frame).
 *
 * UNDO. The old grid stays where the exchange left it: its notes in the states 4..7, its settings in struct big. UNDO is
 * the same exchange back, with nothing to copy; while a load waits it takes the load back (what had changed already,
 * the stopped ones, changes back). It is ours as long as the mark in stock's UNDO copy is (seqfile.h MARK_*): any other
 * step that UNDO can take back ends it, and so do a project load, a .seq load, a pool that fills up.
 *
 * NO ROOM FOR BOTH in the engine's 16,384 notes (two grids of 8,000): the cells take the new grid at once, the engine plays
 * the old one to the bar and nothing from there, the old notes go, the new ones come, and it starts at the next bar. No
 * UNDO then.
 *
 * MEMORY: struct big, permanent, taken at the first LOAD of a .seqgrp (sg_open). Never used: nothing.
 */
#include "seqs/seqfile.h"
#include "midi/ccabs.h"
#include "liverec/liverec.h"
#include "scripts/scr.h"
#include "wavetable/wt_voice.h"

#define SEQS   16u
#define LAYERS 4u
#define CELLS  (SEQS * LAYERS)
#define ALL    0xffffu
#define CAP    24u                        /* a pattern store holds 16 settings */
#define ID_OF(q) (0x100u | ((q) >> 2) << 4 | ((q) & 3u))
#define SG_DOOR 0x80000000u               /* our bit of SL_BARS (clipfile.c's: 0..15) */
#define SPARE_NOTES 512u                  /* left free in a note pool, for what is played or drawn meanwhile */

struct big {                              /* whole words */
    uint8_t st[SEQS][LAYERS][LAYER];      /* the settings of the grid that waits, or that UNDO keeps: stores as the app's */
    uint32_t entry[SEQS][LAYERS][CAP][2];
    struct mod mod[SEQS][LAYERS][MODS];
    uint32_t spare[SEQS][LAYERS];         /* a note list for each pattern state 4..7 (an exchange leaves the old one's) */
    uint16_t note[SEQS][LAYERS][512];
    struct piece piece[CELLS];            /* disk: the file's <cell>s */
};

enum { IDLE, HELD, MOVING };              /* HELD: UNDO's grid is there, nothing is under way */
enum { GO_ON, FOR_PROJECT, TAKEN_BACK, NEW_PROJECT };
struct sg {
    uint8_t volatile st;                  /* first: saveload.c's frame asks only this (SL_SEQS) */
    uint8_t volatile drop;
    uint8_t undo;                         /* the grid that comes is UNDO's (or a load is being taken back) */
    uint8_t shown;                        /* the cells have it already (no room for both) */
    uint8_t twice;                        /* ... and it needs another bar: the one that comes now is empty */
    uint8_t again;                        /* UNDO was pressed while the last steps of the load were left */
    uint8_t back;                         /* what was on its way is being taken back */
    uint8_t res;                          /* how the last load ended, for sg_frame */
    uint8_t sent, self;                   /* (0,0) was sent to the engine this frame (sg_sent), not by us */
    uint8_t volatile bar;                 /* audio: this block holds the bar */
    uint8_t emptied;
    uint16_t volatile left;               /* a bit a sequence (row x 4 + column): still the old one */
    uint16_t volatile turned;             /* ... changed by the audio task, the app's side to do */
    uint16_t run;                         /* ... it ran when this began: it starts at the bar with the others */
    uint16_t dirty, tell, look;           /* ... land: the settings' queue moved since; its settings to tell; to compare */
    uint8_t was[SEQS];                    /* the pattern the old one played */
    uint32_t mark;                        /* UNDO's mark before */
    uint32_t id0, id1, id2;               /* the ids of the notes that were loaded; of those made since it landed: id2 .. */
    uint32_t swap_wp, wp, we, block;      /* the queues' places at the exchange, after our last post; when found empty */
    int64_t at_tick;                      /* audio: that bar; the one waited for so far, -1 none */
    int64_t next_t, next_at;              /* ... a step's end after it, ticks -> sample, the last one worked out */
    uint8_t *seq[SEQS];                   /* the engine's objects */
    struct seqset set[SEQS];              /* the settings of what comes */
    struct big *h;
    struct scan scan;                     /* disk: the look through the file */
    uint32_t notes;
    uint8_t seen[SEQS];
};
_Static_assert(!(sizeof(struct big) & 3u), "sl_perm zeroes words");
_Static_assert(sizeof(struct sg) <= 0x400u, "saveload.h gives seqgrp.c SL_SEQS .. + 0x400");

static struct sg *sg(void)
{
    uint8_t *j = j3_block_b2(), *st = j ? *(uint8_t *const *)(j + J3_SL) : 0;
    return st ? (struct sg *)(st + SL_SEQS) : 0;
}

static volatile uint32_t *door(void) { return (volatile uint32_t *)(*(uint8_t *const *)(j3_block_b2() + J3_SL) + SL_BARS); }
static uint8_t *held(struct sg *g, unsigned q, unsigned l) { return g->h->st[q][l]; }

/* 2.13, GUI or disk task: this script's number goes to another file (scr_load.c). Only the grid that UNDO keeps has any */
void sg_drop_source(unsigned code)
{
    struct sg *g = sg();
    for (unsigned at = 0; g && g->h && at < CELLS; at++) {
        uint8_t *st = held(g, at / LAYERS, at % LAYERS);
        *mods_n(st) = (uint16_t)scr_drop_slots(mods(st), *mods_n(st), code);
    }
}

static struct pat *hidden(struct sg *g, unsigned q) { return PATS(g->seq[q]) + 4; }
static uint32_t eng_id(const struct sg *g, unsigned q) { return *(const uint32_t *)(g->seq[q] + SEQ_ID); }
static uint8_t *load_block(void) { return *(uint8_t *const *)(DISK + 0x2bcu); }
static uint8_t *block_cell(unsigned q, unsigned l) { return BLOCK_SEQ(load_block(), q >> 2, q & 3u) + l * LAYER; }
static int is_grid(unsigned id) { return id == 0x100u; }

/* ---- GUI: the permanent block, once. SL_OK or why not */
static int take(struct sg *g)
{
    if (g->h)
        return SL_OK;
    if (HEAP_TOP - PERM_LOW < sizeof(struct big) + ROOM_LEFT)
        return SL_E_ROOM;
    if (*(const volatile uint8_t *)(j3_block_b2() + J3_WT + WTA_HEAP))
        return SL_E_BUSY;                 /* a file command that uses the heap runs: it may need all of it */
    for (unsigned q = 0; q < SEQS; q++)
        if (!(g->seq[q] = sf_engine(ID_OF(q))))
            return SL_E_BUSY;             /* (all 16 are there from the boot on) */
    struct big *h = sl_perm(sizeof *h);
    for (unsigned q = 0; q < SEQS; q++)
        for (unsigned l = 0; l < LAYERS; l++) {          /* as the app builds its own; its note list is never used */
            uint8_t *p = h->st[q][l];
            *(uint32_t *)p = STORE_VT;
            *(uint32_t *)(p + 4) = (uint32_t)h->entry[q][l];
            p[8] = 0x47;
            *(uint16_t *)(p + 0x0c) = CAP;
            *(uint32_t *)(p + 0x10) = (uint32_t)h->mod[q][l];
            h->spare[q][l] = (uint32_t)h->note[q][l];
        }
    g->h = h;
    return SL_OK;
}

/* ---- the engine's note lists, by hand (seqfile.h list: handles, count, play index, flag, pool) */
#define FILL_NOTES 8u                     /* between two critical sections: under 1,000 instructions */

static void empty(uint32_t *list)
{
    uint32_t *pool = ENG_POOL;
    while (list[1]) {
        fw_crit_in();
        for (unsigned k = 0; k < 4u * FILL_NOTES && list[1]; k++) {
            uint32_t h = ((const uint16_t *)list[0])[--list[1]] & 0x3fffu;
            uint8_t *ev = (uint8_t *)pool[0] + h * 0x18u;
            if (*ev) {                                    /* as FUN_08063cc0 frees one */
                *ev = 0;
                if (h < *(uint16_t *)&pool[2])
                    *(uint16_t *)&pool[2] = (uint16_t)h;
                pool[1]--;
            }
        }
        fw_crit_out();
    }
    list[2] = 0;
}

static void fill(uint32_t *list, const void *from)
{
    event_t ev[FILL_NOTES];
    for (uint32_t i = 0;;) {
        unsigned n = 0;
        while (n < FILL_NOTES && fw_ev_get(from, i, &ev[n]))
            n++, i++;
        fw_crit_in();
        for (unsigned k = 0; k < n; k++)
            fw_ev_insert(list, &ev[k]);
        fw_crit_out();
        if (n < FILL_NOTES)
            break;
    }
    list[2] = 0;
}

static int alike(const void *a, const void *b)
{
    event_t x, y;
    if (((const uint32_t *)a)[1] != ((const uint32_t *)b)[1])
        return 0;
    for (uint32_t i = 0; fw_ev_get(a, i, &x) && fw_ev_get(b, i, &y); i++)
        for (unsigned w = 0; w < 6; w++)
            if (x.w[w] != y.w[w])
                return 0;
    return 1;
}

/* the pattern states 4..7 with nothing in them, a list each */
static void bare(struct sg *g)
{
    for (unsigned q = 0; q < SEQS; q++)
        for (unsigned l = 0; l < LAYERS; l++) {
            uint32_t *list = hidden(g, q)[l].list;
            list[0] = g->h->spare[q][l];
            list[1] = list[2] = list[3] = 0;
            list[4] = (uint32_t)ENG_POOL;
        }
}

/* what the states 4..7 hold goes, they are as the boot left them */
static void let_go(struct sg *g)
{
    for (unsigned q = 0; q < SEQS; q++)
        for (unsigned l = 0; l < LAYERS; l++) {
            uint32_t *list = hidden(g, q)[l].list;
            empty(list);
            g->h->spare[q][l] = list[0];
            list[0] = list[4] = 0;
        }
    if (UNDO_MARK == MARK_GRID || UNDO_MARK == MARK_GRID_WAIT)
        UNDO_MARK = MARK_GONE;
    g->drop = GO_ON;
    g->again = 0;
    DMB();
    g->st = IDLE;
}

/* ---- save */
int sg_snap(unsigned id)
{
    struct sg *g = sg();
    if (!g || !is_grid(id) || !load_block() || g->st == MOVING)
        return SL_E_BUSY;                                  /* (half of it would be the old grid) */
    sf_block_empty(load_block());
    for (unsigned q = 0; q < SEQS; q++)
        for (unsigned l = 0; l < LAYERS; l++)
            sf_copy_all(block_cell(q, l), sf_cell(ID_OF(q), l));
    return SL_OK;
}

void sg_write(void *prn)
{
    for (unsigned c = 0; c < 4; c++)                       /* the project's own order */
        for (unsigned r = 0; r < 4; r++)
            for (unsigned l = 0; l < LAYERS; l++) {
                fx_open(prn, S_CELL);
                fx_sequence(prn, block_cell(r * 4u + c, l), (int)r, (int)c, 1, (int)l);
                fx_close(prn);
            }
}

/* ---- read: disk task */
/* the file's next buffer looked at. SL_OK: it was the last one and all is well */
static int look(struct sg *g, const char *path)
{
    uint32_t fil[FIL_BYTES / 4], n = *(const uint32_t *)(DISK + 0x2b4) & ~0x1ffu, got = 0;
    uint8_t *buf = *(uint8_t *const *)(DISK + 0x2b0);
    struct scan *s = &g->scan;
    for (unsigned i = 0; i < FIL_BYTES / 4; i++)
        fil[i] = 0;
    fw_wdg(WDG);
    if (fw_f_open(fil, path, 1))
        return SL_E_CARD;
    uint32_t size = FIL_SIZE(fil)[0];
    int r = !size || FIL_SIZE(fil)[1] || size <= s->at ? SL_E_BAD : SL_OK;
    if (r == SL_OK && n > size - s->at)
        n = size - s->at;
    if (r == SL_OK && ((s->at && fw_f_lseek(fil, s->at)) || fw_f_read(fil, buf, n, &got) || got != n))
        r = SL_E_CARD;
    fw_f_close(fil);
    if (r == SL_OK)
        r = sf_scan(s, g->h->piece, CELLS, buf, n);
    if (r != SL_OK || s->at < size)
        return r == SL_OK ? SL_WAIT : r;
    if (s->k != CELLS || s->in || s->depth || s->open)
        return SL_E_BAD;
    g->notes = 0;
    for (unsigned k = 0; k < CELLS; k++)
        g->notes += g->h->piece[k].ev;
    return g->notes > POOL_MAX - SPARE_NOTES ? SL_E_ROOM : SL_OK;
}

/* pass: 0 the first one, 1 the look goes on, 2.. a <cell> each */
int sg_read(const char *path, struct sl_res *res, uint16_t *pass)
{
    struct sg *g = sg();
    (void)res;
    if (!g || !g->h || !load_block())
        return SL_E_ROOM;
    int r;
    if (*pass < 2u) {
        if (!*pass)
            for (unsigned i = 0; i < sizeof g->scan / 4u; i++)
                ((volatile uint32_t *)&g->scan)[i] = 0;
        *pass = 1;
        r = look(g, path);
        if (r != SL_OK)
            return r;
        sf_block_empty(load_block());
        for (unsigned q = 0; q < SEQS; q++)
            g->seen[q] = 0;
        *pass = 2;
        return SL_WAIT;
    }
    unsigned k = *pass - 2u;
    r = sf_read_cell(path, &g->h->piece[k], load_block(), g->seen, 1);
    if (r != SL_OK)
        return r;
    *pass = (uint16_t)(*pass + 1u);
    return k + 1u < CELLS ? SL_WAIT : SL_OK;               /* (64 different places: all of them) */
}

/* ---- the exchange, audio task */
/* once a block while SL_BARS has our bit (seqsrc.c), before the engine's own tick */
void sg_bar(const uint8_t *engine, uint8_t *sl)
{
    struct sg *g = (struct sg *)(sl + SL_SEQS);
    if (g->bar || !engine[0x38] || !(g->left | g->run)) {  /* the block before was it; stopped, it is the GUI task's */
        if (g->bar)
            sf_arm_all(sl, 0);
        g->bar = 0;
        if (!engine[0x38])
            g->run = 0;
        g->at_tick = -1;
        __atomic_fetch_and((uint32_t *)(sl + SL_BARS), ~SG_DOOR, __ATOMIC_SEQ_CST);
        return;
    }
    int64_t now = *(const int64_t *)(engine + 0x30), at;
    /* the first bar from this block's start on (`now`, to the nearest tick), as clipfile.c's */
    int64_t bar = now < 0 ? 0 : (int64_t)(((uint32_t)now + LR_BAR_TICKS - 1u) / LR_BAR_TICKS * LR_BAR_TICKS);
    int64_t in = -1, was = g->at_tick;
    if (was < 0 || bar - was != LR_BAR_TICKS) {
        sf_tick_pos(&at, (uint8_t *)(uint32_t)engine, bar);
        in = at - *(const int64_t *)engine;
        if (in >= 128 || (in < 0 && bar != was)) {
            g->at_tick = in < 0 ? -1 : bar;
            return;
        }
    } else
        bar = was;
    if (in < 0)                                            /* a MIDI clock moved it to before this block: now, then */
        at = *(const int64_t *)engine;
    g->at_tick = bar;
    g->next_t = -1;
    for (uint32_t m = g->left | g->run; m; m &= m - 1u) {
        uint8_t *seq = g->seq[__builtin_ctz(m)];
        if (seq[SEQ_RUNS]) {                               /* its loop's last step, over there */
            *(int32_t *)(seq + SEQ_STEP) = 0x1ff;
            *(int64_t *)(seq + SEQ_NEXT) = at;
        }
    }
    g->run = 0;
    g->bar = 1;
    sf_arm_all(sl, 1);
}

/* the next step of a sequence that has just begun at the bar: sf_next_step's first turn, the 16 of them often the same */
static void next_step(struct sg *g, uint8_t *seq, uint8_t *clock, int64_t pos)
{
    static const uint16_t steps960[15] = {30720, 15360, 7680, 3840, 1920, 1280, 960, 640, 480, 320, 240, 160, 120, 80, 60};
    struct pat *p = PLAYING(seq);
    if (p->len - 3u > 11u || p->count < 2u || *(const uint32_t *)(seq + SEQ_M_LEN + 0x24) || *(const uint32_t *)(seq + SEQ_M_COUNT + 0x24)) {
        int64_t sl = 0, lo;                                /* longer than a bar, a single step, a CC on them: its own way */
        fw_step_ticks(&sl, seq);
        if (sl > (int64_t)LR_BAR_TICKS) {                  /* on a line of its own steps, as stock starts one */
            lo = fw_div(g->at_tick, sl) * sl;
            p->base = g->at_tick - lo < lo + sl - g->at_tick ? lo : lo + sl;
        } else
            p->base = g->at_tick;
        sf_next_step(seq, clock, pos);
        return;
    }
    p->base = g->at_tick;                                  /* (a bar is a whole number of these) */
    int64_t t = g->at_tick + steps960[p->len];
    if (t != g->next_t) {
        g->next_t = t;
        sf_tick_pos(&g->next_at, clock, t);
    }
    *(int32_t *)(seq + SEQ_STEP) = 0;
    *(int64_t *)(seq + SEQ_NEXT) = g->next_at;
}

/* the app is told the pattern that plays, as a pattern change does it */
static void to_app(uint8_t *seq, uint32_t e, int32_t a, uint32_t what, uint32_t num)
{
    uint32_t w[6] = {what, (uint32_t)a, *(const uint32_t *)(seq + SEQ_ID), num, seq[SEQ_QUIET], 0};
    fw_to_app(e + Q_APP, w);
}

/* The engine's queue to the app (e + Q_APP) has 64 places a block, a message more is lost without a word, and it carries MIDI
   OUT's note-ons and note-offs (0x50, 0x51; FUN_0804cb1c sends them): 16 sequences that end and begin on one sample can
   ask for twice that. Four of its kinds nobody reads there (FUN_08053164's table 0x0805322c and FUN_0804cb1c's 0x0804d02c
   send them to their loops: a pad's and a key's own note, 0x11, 0x12, 0x54, 0x55): they make room from message `from` on.
   own: these are an fw_release's, whose last one (0x49, "no step plays") is overtaken by the new pass's first step */
#define APP_MSGS 64u
static uint32_t thin(uint32_t e, uint32_t from, int own)
{
    struct one { uint32_t w[6]; } *m = (struct one *)(e + Q_APP);
    volatile uint32_t *count = (volatile uint32_t *)&m[APP_MSGS];
    uint32_t n = *count, k = from;
    for (uint32_t i = from; i < n; i++) {
        uint32_t t = m[i].w[0] & 0xffu;
        if (t == 0x11u || t == 0x12u || t == 0x54u || t == 0x55u || (own && t == 0x49u))
            continue;
        if (k != i)
            m[k] = m[i];
        k++;
    }
    if (k < n)
        *count = k;
    return k < n ? k : n;
}

/* seqfile.c sf_wrap, in the block that holds the bar: a player call of length 0 with the step at 0. e: the engine's event
   side */
void sg_wrap(uint8_t *seq, const void *clock, int32_t a, uint32_t e)
{
    struct sg *g = sg();
    uint32_t id = *(const uint32_t *)(seq + SEQ_ID), q = (id >> 6 | id) & 15u;
    if (!(g->left >> q & 1u) || g->seq[q] != seq)
        return;
    const struct pat *c = *(struct pat *const *)(seq + SEQ_NEXTPAT);
    if (c && c->at != -1 && (int32_t)((uint32_t)c->at - *(const uint32_t *)clock - (uint32_t)a) < 128 - a)
        return;                                            /* stock changes the pattern right after this call, then calls again */
    const struct seqset *s = &g->set[q];
    int other = PLAYING(seq)->num != s->act && !seq[SEQ_QUIET];
    if (other)
        fw_pat_stop(seq, a, e);
    uint32_t v = *(const uint32_t *)(seq + SEQ_VOICES);
    if (v) {
        uint32_t n = *(const uint32_t *)(e + Q_APP + APP_MSGS * 24u);
        if (n + 2u * v > APP_MSGS - 16u)                   /* (two a note, and what this one's first step says) */
            n = thin(e, 0, 0);
        fw_release(seq, a, e, 0);
        thin(e, n, 1);
    }
    if (!sf_engine_has(s, seq))
        sf_keys_off(seq, e);                               /* keys held on it live: their note-offs would go elsewhere */
    rt_drop(seq);
    g->was[q] = (uint8_t)sf_swap(seq, s->act);
    sf_put(seq, s);
    uint8_t *st = held(g, q, s->act);
    if (*mods_n(st))
        sf_bind(st, seq);
    next_step(g, seq, (uint8_t *)(uint32_t)clock, *(const int64_t *)clock + a);
    if (other) {
        fw_pat_start(seq, a, e);
        to_app(seq, e, a, 0x69, s->act);
        to_app(seq, e, a, 0x4e, s->act);
    }
    g->swap_wp = Q_PARAM_WR;
    g->left &= (uint16_t)~(1u << q);
    g->turned |= (uint16_t)(1u << q);
}

/* ---- the GUI task's side */
static int clock_runs(void) { return ENG[0x38] != 0; }
static int runs(const uint8_t *seq) { return clock_runs() && *(const volatile uint8_t *)(seq + SEQ_RUNS); }
static int heard(const uint8_t *seq) { return seq[SEQ_ON] && !seq[SEQ_SONG] && !*(const volatile uint8_t *)(seq + SEQ_MUTED); }

/* sequence q is ready for the exchange: struct big's settings of it, in the engine's form */
static void ready(struct sg *g, unsigned q)
{
    uint8_t *l0 = held(g, q, 0);
    struct pat *p = hidden(g, q);
    sf_settings(&g->set[q], l0);
    sf_by_cc(l0, held(g, q, g->set[q].act));
    for (unsigned l = 0; l < LAYERS; l++) {
        const uint8_t *s = held(g, q, l);
        p[l].len = fw_get(s, P_LEN);
        p[l].count = fw_get(s, P_COUNT);
        p[l].gate = (float)(int32_t)fw_get(s, P_DUTY) / 1000.0f;
    }
}

/* the sequences of `mask` begin their way */
static void start(struct sg *g, uint32_t mask)
{
    uint32_t run = 0;
    for (unsigned q = 0; q < SEQS; q++)
        if (mask >> q & 1u) {
            ready(g, q);
            if (runs(g->seq[q]))
                run |= 1u << q;
        }
    DMB();
    fw_crit_in();
    g->at_tick = -1;
    g->run = (uint16_t)run;
    g->left = (uint16_t)mask;
    fw_crit_out();
    g->st = MOVING;
}

/* the settings and the CC records of a cell <-> struct big's */
static void trade(uint8_t *a, uint8_t *b)
{
    uint32_t *x = *(uint32_t *const *)(a + 4), *y = *(uint32_t *const *)(b + 4);
    uint32_t n = *(const uint16_t *)(a + 0x0a), m = *(const uint16_t *)(b + 0x0a);
    n = n > CAP ? CAP : n;
    m = m > CAP ? CAP : m;
    for (uint32_t i = 0; i < 2u * (n > m ? n : m); i++) {
        uint32_t t = x[i];
        x[i] = y[i];
        y[i] = t;
    }
    *(uint16_t *)(a + 0x0a) = (uint16_t)m;
    *(uint16_t *)(b + 0x0a) = (uint16_t)n;
    struct mod tmp[MODS];
    n = sf_copy_mods(tmp, mods(a), *mods_n(a));
    *mods_n(a) = (uint16_t)sf_copy_mods(mods(a), mods(b), *mods_n(b));
    *mods_n(b) = (uint16_t)sf_copy_mods(mods(b), tmp, n);
}

/* a note of the grid that was loaded, or made in it since */
static int loaded(const struct sg *g, uint32_t id) { return id - g->id0 < g->id1 - g->id0 || id >= g->id2; }

/* the engine's list -> the cell's. A note that is none of the grid that came (an edit of the old one, sent in the moment
   between the exchange and this) stays out: sf_compare takes it out of the engine's */
static void to_cell(struct sg *g, uint8_t *c, const uint32_t *list)
{
    event_t ev;
    for (unsigned k = 0; k < 4; k++) {                     /* (a message or a take may move the list meanwhile) */
        uint32_t n = *(volatile const uint32_t *)&list[1], rd = Q_EV_RD;
        fw_list_clear(c + 0x18);
        for (uint32_t i = 0; fw_ev_get(list, i, &ev); i++)
            if (loaded(g, ev.w[3]) != g->undo)
                fw_ev_insert(c + 0x18, &ev);
        if (n == *(volatile const uint32_t *)&list[1] && rd == Q_EV_RD)
            break;
    }
}

/* sequence q has changed in the engine: the app's side */
static void land(struct sg *g, unsigned q)
{
    unsigned id = ID_OF(q);
    if (!(RCC_AHB4ENR & BKPRAMEN)) {
        RCC_AHB4ENR |= BKPRAMEN;
        (void)RCC_AHB4ENR;
    }
    SEQMODE_TAG = 0;                                       /* a mode switched there and back gives no note of the grid before back */
    if (!g->shown) {
        struct pat *p = PATS(g->seq[q]);
        uint8_t *l0 = sf_cell(id, 0);
        uint32_t plays = fw_get(l0, P_PLAYS);              /* it keeps its own play state */
        for (unsigned l = 0; l < LAYERS; l++) {
            uint8_t *c = sf_cell(id, l);
            if (!alike(p[l + 4u].list, c + 0x18)) {        /* the old one as it was on the screen */
                empty(p[l + 4u].list);
                fill(p[l + 4u].list, c + 0x18);
            }
            trade(c, held(g, q, l));
            to_cell(g, c, p[l].list);
        }
        if (g->was[q] < LAYERS)
            fw_set(held(g, q, 0), P_ACTIVE, g->was[q]);
        fw_set(l0, P_PLAYS, plays);
        struct msg m = {0x66, 0, TAG, (uint16_t)id, 0, 0, 0, 0};
        fw_gui_post(APP + 0x30, &m);
        APP[APP_CHANGED] = 1;
        SONG_LATER();
    }
    if (Q_PARAM_WR != g->swap_wp)
        g->dirty |= (uint16_t)(1u << q);                   /* a setting was sent in between, a CC record perhaps */
    g->tell |= (uint16_t)(1u << q);
}

/* the exchange here and now: one that does not run or is not heard */
static int at_once(struct sg *g, unsigned q)
{
    uint8_t *seq = g->seq[q];
    fw_crit_in();
    int r = runs(seq), now = (g->left >> q & 1u) && (!r || !heard(seq));
    if (now) {
        g->was[q] = (uint8_t)sf_swap(seq, g->set[q].act);
        sf_put(seq, &g->set[q]);
        if (r) {
            int64_t t, sl = 0;
            fw_step_ticks(&sl, seq);
            fw_now_ticks(&t, ENG, 0);
            PLAYING(seq)->base = sl > 0 ? fw_div(t, sl) * sl : t;
            sf_next_step(seq, ENG, *(const int64_t *)ENG);
        }
        g->left &= (uint16_t)~(1u << q);
        g->swap_wp = Q_PARAM_WR;
    }
    fw_crit_out();
    return now;
}

/* everything posted has been taken, and the block it was taken in has ended (as seqfile.c drained) */
static int drained(struct sg *g)
{
    if (!g->emptied) {
        if ((int32_t)(Q_PARAM_RD - g->wp) < 0 || (int32_t)(Q_EV_RD - g->we) < 0)
            return 0;
        g->emptied = 1;
        g->block = BLOCKS;
        return 0;
    }
    return BLOCKS - g->block >= 2u;
}

/* what a load tells the rest of the unit, a queue's worth of settings a frame. Never (0,0) and (3,3) in one: that is a new
   project's sign (ccabs.c cca_seq, sf_sent) */
#define TELL_ROOM 24u                     /* 9 records undone, 12 made */
static void tell(struct sg *g)
{
    int first = g->tell & 1;
    for (unsigned q = 0, n = 0; q < SEQS && n < SEQS / 2u; q++) {
        if (!(g->tell >> q & 1u))
            continue;
        if (Q_PARAM_WR - Q_PARAM_RD > Q_ROOM - TELL_ROOM || (q == 15u && first))
            break;
        n++;
        struct ref r = {REF_VT, (uint16_t)ID_OF(q), 0};
        uint8_t *l0 = sf_cell(ID_OF(q), 0);
        g->self = 1;
        sm_mode_b2(l0, fw_get(l0, P_MODE));
        g->self = 0;
        if (g->dirty >> q & 1u)
            sf_unbind(eng_id(g, q));
        cca_seq_new(q);
        fw_mods_send(APP, &r);
        g->tell &= (uint16_t)~(1u << q);
        g->dirty &= (uint16_t)~(1u << q);
        g->look |= (uint16_t)(1u << q);
        g->wp = Q_PARAM_WR;
        g->we = Q_EV_WR;
        g->emptied = 0;
    }
}

/* the notes of the cells -> the states 4..7, their settings -> struct big (no room for both: the old ones have gone) */
static void second(struct sg *g)
{
    for (unsigned q = 0; q < SEQS; q++)
        for (unsigned l = 0; l < LAYERS; l++) {
            uint8_t *c = sf_cell(ID_OF(q), l), *s = held(g, q, l);
            sf_copy_settings(s, c);
            *mods_n(s) = (uint16_t)sf_copy_mods(mods(s), mods(c), *mods_n(c));
            empty(hidden(g, q)[l].list);
        }
    for (unsigned q = 0; q < SEQS; q++)
        for (unsigned l = 0; l < LAYERS; l++)
            fill(hidden(g, q)[l].list, sf_cell(ID_OF(q), l) + 0x18);
    g->twice = 0;
    start(g, ALL);
}

/* the load (or its UNDO) that waits goes back: what has changed already changes back, the rest never did */
static void take_back(struct sg *g)
{
    fw_crit_in();
    uint32_t left = g->left;
    g->left = g->run = 0;
    uint32_t turned = g->turned;
    g->turned = 0;
    fw_crit_out();
    for (uint32_t m = turned; m; m &= m - 1u)
        land(g, (unsigned)__builtin_ctz(m));
    g->undo = !g->undo;
    g->back = 1;
    start(g, ALL & ~left);
}

/* GUI, each frame while st is not IDLE (saveload.c sl_frame) */
void sg_tick(void)
{
    struct sg *g = sg();
    if (!g || g->st == IDLE)
        return;
    g->sent = 0;
    if (g->st == HELD) {
        if (g->drop || UNDO_MARK != MARK_GRID || ENG_POOL[1] > POOL_MAX - SPARE_NOTES)
            let_go(g);
        return;
    }
    if (g->drop == NEW_PROJECT) {                          /* the cells are the new project's, and they stay */
        fw_crit_in();
        g->left = g->turned = g->run = 0;
        fw_crit_out();
        g->res = SL_E_BUSY;
        g->look = ALL;                                     /* (what it sent to the engine may have gone to ours) */
        g->tell = g->dirty = 0;
        if (!drained(g))
            return;
        for (unsigned q = 0; q < SEQS; q++)
            sf_compare(g->seq[q], ID_OF(q), &g->set[q]);
        g->look = 0;
        let_go(g);
        return;
    }
    if (g->drop && !g->back && !g->shown) {
        if (g->left) {
            g->res = g->drop == TAKEN_BACK ? SL_OK : SL_E_BUSY;
            take_back(g);
        } else if (g->drop == TAKEN_BACK) {                /* the audio task was faster: it is done, and UNDO comes after it */
            g->drop = GO_ON;
            g->again = 1;
        }
    }
    fw_crit_in();
    uint32_t turned = g->turned;
    g->turned = 0;
    fw_crit_out();
    for (; turned; turned &= turned - 1u)
        land(g, (unsigned)__builtin_ctz(turned));
    for (uint32_t m = g->left; m; m &= m - 1u) {
        unsigned q = (unsigned)__builtin_ctz(m);
        if (at_once(g, q))
            land(g, q);
    }
    fw_crit_in();
    uint32_t left = g->left;
    if ((left | g->run) && clock_runs() && !g->bar)
        __atomic_fetch_or((uint32_t *)door(), SG_DOOR, __ATOMIC_SEQ_CST);
    fw_crit_out();
    if (!left && !g->turned) {
        if (g->twice) {
            second(g);
            return;
        }
        if (!g->undo && UNDO_MARK != MARK_GRID && UNDO_MARK != MARK_GONE) {
            if (UNDO_MARK != MARK_GRID_WAIT)
                g->mark = MARK_GONE;                       /* a step of its own meanwhile (MARK_NONE: a change of Step Mode): of the old
                                                              grid, or of ours? */
            UNDO_MARK = MARK_GRID;
        }
    }
    if (g->tell) {
        tell(g);
        return;
    }
    if (left || g->turned || !drained(g))
        return;
    for (uint32_t n = 0; g->look && n < 4096u; g->look &= (uint16_t)(g->look - 1u)) {
        unsigned q = (unsigned)__builtin_ctz(g->look);
        for (unsigned l = 0; l < LAYERS; l++)
            n += 256u + notes_of(sf_cell(ID_OF(q), l));
        sf_compare(g->seq[q], ID_OF(q), &g->set[q]);
    }
    if (g->look)
        return;
    if (g->undo || g->shown) {                             /* what is left in the states 4..7 nobody wants */
        uint32_t back = g->mark;
        int mine = UNDO_MARK == MARK_GRID || UNDO_MARK == MARK_GRID_WAIT;
        let_go(g);
        if (mine)
            UNDO_MARK = back;
        return;
    }
    if (g->drop) {
        let_go(g);
        return;
    }
    if (!g->back)
        g->id2 = *(const uint32_t *)NOTE_IDS;
    g->st = HELD;
    if (g->again) {
        g->again = 0;
        sg_undo();
    }
}

/* GUI, sl_load before the file is asked for: may one be loaded now? */
int sg_open(void)
{
    struct sg *g = sg();
    if (!g || g->st == MOVING || sf_stands())
        return SL_E_BUSY;
    return take(g);
}

int sg_begin(unsigned id)
{
    struct sg *g = sg();
    if (!g || !g->h || !is_grid(id) || g->st == MOVING || sf_stands())
        return SL_E_BUSY;
    uint32_t n = 0, old_e = 0, old_a = 0;
    for (unsigned q = 0; q < SEQS; q++)
        for (unsigned l = 0; l < LAYERS; l++) {
            n += notes_of(block_cell(q, l));
            old_a += notes_of(sf_cell(ID_OF(q), l));
            old_e += PATS(g->seq[q])[l].list[1];
            if (g->st == HELD)
                old_e += hidden(g, q)[l].list[1];          /* (UNDO's go in any case) */
        }
    if (ENG_POOL[1] - old_e + n + SPARE_NOTES > POOL_MAX || APP_POOL[1] - old_a + n + SPARE_NOTES > POOL_MAX)
        return SL_E_ROOM;
    sg_forget();
    int both = ENG_POOL[1] + n + SPARE_NOTES <= POOL_MAX && APP_POOL[1] + n + SPARE_NOTES <= POOL_MAX;
    g->mark = UNDO_MARK;
    g->id0 = *(const uint32_t *)NOTE_IDS;
    bare(g);
    for (unsigned q = 0; q < SEQS; q++)
        for (unsigned l = 0; l < LAYERS; l++) {
            uint8_t *from = block_cell(q, l), *s = held(g, q, l);
            sf_copy_settings(s, from);
            *mods_n(s) = (uint16_t)sf_copy_mods(mods(s), mods(from), *mods_n(from));
            fw_renum(from + 0x18, NOTE_IDS, 1);
            if (both)
                fill(hidden(g, q)[l].list, from + 0x18);
            else
                fw_list_clear(sf_cell(ID_OF(q), l) + 0x18);
        }
    g->id1 = *(const uint32_t *)NOTE_IDS;
    g->id2 = ~0u;
    if (!both)
        for (unsigned q = 0; q < SEQS; q++) {              /* the cells take it now */
            uint32_t plays = fw_get(sf_cell(ID_OF(q), 0), P_PLAYS);
            for (unsigned l = 0; l < LAYERS; l++) {
                uint8_t *c = sf_cell(ID_OF(q), l);
                sf_copy_settings(c, held(g, q, l));
                *mods_n(c) = (uint16_t)sf_copy_mods(mods(c), mods(held(g, q, l)), *mods_n(held(g, q, l)));
                event_t ev;
                for (uint32_t i = 0; fw_ev_get(block_cell(q, l) + 0x18, i, &ev); i++)
                    fw_ev_insert(c + 0x18, &ev);
            }
            fw_set(sf_cell(ID_OF(q), 0), P_PLAYS, plays);
            struct msg m = {0x66, 0, TAG, (uint16_t)ID_OF(q), 0, 0, 0, 0};
            fw_gui_post(APP + 0x30, &m);
            APP[APP_CHANGED] = 1;
            SONG_LATER();
        }
    UNDO_MARK = both ? MARK_GRID_WAIT : MARK_GONE;
    g->shown = g->twice = !both;
    g->undo = g->again = g->back = 0;
    g->drop = GO_ON;
    g->tell = g->dirty = g->look = 0;
    g->turned = 0;
    g->emptied = 0;
    g->wp = Q_PARAM_WR;
    g->we = Q_EV_WR;
    g->res = SL_OK;
    start(g, ALL);
    sg_tick();                                             /* what does not play changes in this very frame */
    return SL_WAIT;
}

int sg_frame(void)
{
    const struct sg *g = sg();
    return !g ? SL_E_BUSY : g->st == MOVING ? SL_WAIT : g->res;
}

/* GUI, seqclip_b2.c: the grid's UNDO, before a .seq's and stock's. 1 = ours: the grid the last .seqgrp replaced comes back
   at the bar, or the load that waits is taken back; 0 = the next one's */
int sg_undo(void)
{
    struct sg *g = sg();
    if (!g || !g->h)
        return 0;
    uint32_t m = UNDO_MARK;
    if (m == MARK_GONE)
        return 1;                                          /* what stock's copy holds is of a grid that is gone */
    if (m == MARK_GRID_WAIT) {
        if (g->st == MOVING && !g->undo && !g->drop)
            g->drop = TAKEN_BACK;
        return 1;
    }
    if (m != MARK_GRID)
        return 0;
    if (g->st == HELD && !sl_big() && !sf_stands()) {
        g->undo = 1;
        g->back = 0;
        g->tell = g->dirty = g->look = 0;
        g->emptied = 0;
        g->wp = Q_PARAM_WR;
        g->we = Q_EV_WR;
        start(g, ALL);
        sg_tick();
    } else if (g->st == MOVING && !g->undo)
        g->again = 1;                                      /* it has just landed: right after it */
    return 1;
}

/* disk task: a project load, Pack or Clean is next */
int sg_cancel(void)
{
    struct sg *g = sg();
    if (!g || g->st == IDLE)
        return 0;
    fw_crit_in();
    if (g->drop != NEW_PROJECT)                            /* (then the cells are not ours any more) */
        g->drop = FOR_PROJECT;
    fw_crit_out();
    return 1;
}

/* GUI, seqfile.c sf_sent: sequence q goes to the engine. All 16 in one frame is a new project */
void sg_sent(unsigned q)
{
    struct sg *g = sg();
    if (!g || g->st == IDLE || g->self)
        return;
    if (!q)
        g->sent = 1;
    else if (q == 15u && g->sent)
        g->drop = NEW_PROJECT;
}

/* GUI: a load or its UNDO is on its way */
int sg_stands(void)
{
    const struct sg *g = sg();
    return g && g->st == MOVING;
}

/* GUI: the grid UNDO keeps goes */
void sg_forget(void)
{
    struct sg *g = sg();
    if (g && g->st == HELD)
        let_go(g);
}

int sg_waiting(unsigned id)
{
    const struct sg *g = sg();
    return g && g->st == MOVING && (id & ~0x33u) == 0x100u && (g->left >> ((id >> 2 & 0xcu) | (id & 3u)) & 1u);
}
