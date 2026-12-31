/*
 * A project too big for the memory: preset.xml read in pieces. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2:
 * stock at fixed addresses, no memset / memcpy.
 *
 * Stock's project loader (FUN_08096ad8, disk task: a project load 0x22, Pack 0x23, Clean 0x24) reads the whole file and
 * makes a tree of it on the heap, 4.4 to 4.8 times the file. Over what is free there, the allocator never comes back
 * (`b .` at 0x0808a37c): about 1,900 notes, and the engine holds 15,360 (16,384 with the song's sections).
 *
 * THE TWO DOORS (patches/bigproj.py), both inside the loader, so each of its callers comes through them:
 *   bp_open_b2   in the place of FUN_080971cc(path, buffer, its size, document), "read the file, parse it"
 *   bp_next_b2   in the place of FUN_08049f10(cell, "cell"), "the next <cell>", at the end of the loader's loop
 * Everything else is stock's own code: what the project's settings are before the file is read, what a <cell> does, in the
 * order of the file, and what follows the last one.
 *
 * A FILE THAT FITS is read and parsed by the calls stock's FUN_080971cc makes, in its order, from one opening of the file
 * (its size is known only then). What the tree takes is worked out before it is built, from a count of the text's elements,
 * attributes and texts once it is in memory (fits), and held against what is free before the text came.
 *
 * ONE THAT DOES NOT is looked through first (scan: the tags as stock's parser takes them, where each <cell> begins and
 * ends, what each takes), then the document the loader sees is, one after the other,
 *   1. the file without its <cell>s, but for the first few: the older format's <track>s, the version, whatever else there is
 *   2. a run of <cell>s, in the file's order, as many as go in PIECE bytes of memory, or one alone that is bigger
 * each time bp_next_b2 is asked for a cell and the document has none left: the document is destroyed (its memory goes back)
 * and built again on the next piece, and its first <cell> is the answer. Nothing keeps a pointer into the old one: the loop
 * reads its cell to the end before it asks. What this needs (struct big, the list of the pieces) is a block of the heap,
 * known by the document's first error string (+ 0x30, 0 in a document without an error), given back after the last piece.
 *
 * IT CANNOT BE READ (one <cell> bigger than the room, a broken file, the card gone): the loader answers 0, as it does for
 * any file it cannot read, and stock goes on as ever (the older file's name, then the first project of the list that can be
 * read, else a new one: never half a project). In the middle of the pieces that answer is a word of the loader's own frame
 * ([sp, #8], kept there while its loop runs; the document is at [sp, #304]). Then the GUI says why (bp_frame), of a file
 * that fits too: stock says nothing. (One that is not there is no news: stock tries two names.) A Pack whose file cannot
 * be read ends without an answer in stock, and the unit's screens wait for it for ever: it is answered here, as a Pack
 * that failed.
 *
 * NEW OVER A FILE THAT IS THERE. When nothing on the card can be read stock makes a new project named "New Preset" (command
 * 0x15), and it writes it over what has that name: the only project of the card, read badly twice, was gone. Any 0x15 whose
 * preset.xml is there first renames it (preset.old, "preset 2.old", ...: FatFs renames onto no file). It cannot be renamed:
 * stock's step runs without the FIL its writer needs (savexml.c: no FIL, nothing written), and what is on the card stays.
 * Only what 0x15 itself wrote a moment ago is written over as ever: a card that takes files and gives none back has stock
 * try again and again, and each round would leave an empty project behind.
 */
#include <stdint.h>
#include "core/j3.h"
#include "liverec/liverec.h"
#include "scripts/scr.h"
#include "files/saveload.h"

#define FN(a) ((a) | 1u)
#define MGR ((uint8_t *)0x2401f508u)                      /* the disk task's file command object */
#define FIL_PTR (*(void *volatile *)0x24020084u)          /* the FIL stock's own reader uses */
#define HEAP_TOP (*(const volatile uint32_t *)0x24000088u)
#define PERM_LOW (*(const volatile uint32_t *)0x2400008cu)
#define WDG_STAMPS ((void *)0x2400a584u)
#define fw_halloc ((void *(*)(uint32_t))FN(0x08044404))   /* never fails: out of room it hangs */
#define fw_hfree ((void (*)(void *))FN(0x08044470))
#define fw_memcpy ((void (*)(void *, const void *, uint32_t))FN(0x080c8d0c))
#define fw_memset ((void (*)(void *, int, uint32_t))FN(0x080c8d5e))
#define fw_wdg ((void (*)(void *))FN(0x080469c4))
#define fw_file_step ((void (*)(void *))FN(0x08092f5c))               /* the disk task's file command step */
#define CMD_NEW 0x15u
#define CMD_LOAD 0x22u
#define CMD_PACK 0x23u
#define CMD_LAST 5u                                       /* the last project's name kept: follows each load */
#define fw_cstr ((const char *(*)(const void *))FN(0x080460ba))
#define fw_preset_path ((char *(*)(char *, void *, const char *))FN(0x08091860))      /* -> \Presets\NAME\preset.xml, 256 at most */
#define NEW_PRESET ((const char *)0x080cf3c0)             /* "New Preset", the app's own New (0x0809e510, 0x0809e8d4, 0x080a2d9c) */
#define fw_count ((void (*)(volatile uint32_t *))FN(0x08040bac))      /* dmb, then + 1 */
#define fw_f_open ((int (*)(void *, const char *, int))FN(0x08086534))
#define fw_f_read ((int (*)(void *, void *, uint32_t, uint32_t *))FN(0x08086866))
#define fw_f_lseek ((int (*)(void *, uint64_t))FN(0x08086d96))
#define fw_f_close ((int (*)(void *))FN(0x08086d76))
#define fw_f_stat ((int (*)(const char *, void *))FN(0x0808724a))
#define fw_f_rename ((int (*)(const char *, const char *))FN(0x080876c8))   /* never onto a name that is there */
#define fw_doc ((void (*)(void *, int, int))FN(0x0804ac6c))           /* XMLDocument, as the loader builds it: (1, 0) */
#define fw_doc_parse ((int (*)(void *, const char *, uint32_t))FN(0x0804b018))
#define fw_doc_end ((void (*)(void *))FN(0x080499d0))
#define fw_child ((void *(*)(void *, const char *))FN(0x08049ea4))
#define fw_next ((void *(*)(void *, const char *))FN(0x08049f10))
#define FIL_BYTES 0x58u
#define FIL_SIZE(f) (*(const uint32_t *)((const uint8_t *)(f) + 0x10))
#define FA_READ 1
enum { FR_OK, FR_NO_FILE = 4, FR_NO_PATH, FR_EXIST = 8 };
#define SECTOR 512u
#define DMB() __asm__ volatile("dmb" ::: "memory")

/* the document and the loader's frame around it (0x08096ad8: sub sp, #684) */
#define EL_DOC 4u                         /* an element's document */
#define DOC_ERR1 0x30u                    /* its first error string: ours while pieces are left */
#define DOC_IN_FRAME 304u                 /* add r0, sp, #304 */
#define FRAME_RESULT 8u                   /* str r5, [sp, #8] @0x08096d14, ldr r5, [sp, #8] @0x0809701a */

/* what the parser takes of the heap, from its allocator's own numbers (saveload.c look()) */
#define NODE_BYTES 0x34u
#define TEXT_BYTES 0x30u
#define ATTR_BYTES 0x24u
#define POOLS_BYTES (5u * 0x1010u + 0x800u)
#define ROOM_AFTER 0x4000u
#define DEPTH_MAX 16
#define PIECE 0x28000u                    /* what a run of <cell>s takes at most: 160 KB, about 30 KB of text */
#define FIRST 0x80000000u                 /* struct piece bytes: a part of the first document */

struct piece {
    uint32_t at, bytes, cost;
};
struct big {
    uint32_t magic, n, k, cap;            /* the pieces, the next one to read, the room for them */
    struct piece p[];
};
#define MAGIC 0x50474942u                 /* "BIGP" */
#define DISK_BUF (*(uint8_t *const *)(MGR + 0x2b0))
#define DISK_BUF_SIZE (*(const uint32_t *)(MGR + 0x2b4))

/* J3_BIGP: what the disk task has to say, for the GUI. Both write it, so each change is one atomic step */
#define N_WHY 0x7fu                       /* SL_E_*: a project could not be read here; the command still runs */
#define N_OWN 0x80u                       /* disk: "New Preset" on the card is what 0x15 wrote, nothing was loaded or saved since */
#define N_KEPT 0x7f00u                    /* k: 0x15 found a file, it is preset.old (1), "preset k.old" now */
#define KEPT_MAX 99u
#define N_WAIT 0x10000u                   /* GUI, + 1: frames since it was asked to say it (saveload.c sl_tell) */
#define NOTE(j) ((uint32_t *)(void *)((j) + J3_BIGP))
#define SET(w, bits) __atomic_fetch_or(w, bits, __ATOMIC_SEQ_CST)
#define CLEAR(w, bits) __atomic_fetch_and(w, ~(bits), __ATOMIC_SEQ_CST)

uint8_t *j3_block_b2(void);

static __attribute__((noinline)) uint32_t room(void)
{
    uint32_t top = HEAP_TOP, low = PERM_LOW;
    return top > low ? top - low : 0u;
}

/* the heap a text of this cost takes (cost: twice its bytes, its elements, its attributes, its texts) */
static uint32_t whole(uint32_t cost)
{
    return cost + (cost >> 6) + POOLS_BYTES + ROOM_AFTER;
}

/* ---- a file in memory: does its tree fit? Its elements, attributes and texts, each a little over rather than under. The room
   its text already took is counted (left: before that). A project with LIVE REC takes needs the pool and the arena too, one with
   scripts their block, if this start has not taken them yet: without room for them the takes, the scripts would be left out */
static __attribute__((optimize("O2"))) int fits(char *text, uint32_t size, uint32_t left)
{
    uint32_t cost = 2u * size, open = 0, takes = 0, scripts = 0;
    text[size] = '<';                                      /* (stops the look at the end, whatever the text holds) */
    for (const char *t = text;;) {
        uint32_t ch;
        do
            ch = (uint8_t)*t++ - (uint32_t)'<';
        while (ch > 2u);
        if (ch == 1u) {                                    /* '=' */
            cost += ATTR_BYTES;
            takes |= (uint32_t)(t[0] == '"' && t[1] == 'l' && t[2] == 'v');     /* src="lv..." */
            scripts |= (uint32_t)(t[0] == '"' && t[1] == 'j' && t[2] == 's' && t[3] == ':');
        } else if (ch) {                                   /* '>': one in a text, unless it ends a tag */
            cost += open ? 0u : TEXT_BYTES;
            open = 0;
        } else {                                           /* '<', and what stands before it */
            const char *p = t - 1;
            if (p >= text + size)
                break;
            while (p > text && (uint8_t)p[-1] <= ' ')
                p--;
            cost += (t[0] != '/' ? NODE_BYTES : 0u) + (p > text && p[-1] != '>' ? TEXT_BYTES : 0u);
            open = 1;
        }
    }
    text[size] = 0;
    uint32_t need = whole(cost);
    if (takes && !lr_pool(0))
        need += sizeof(struct lr_pool) + sizeof(struct lr_arena) + 2u * LR_MARGIN;
    if (scripts)
        need += scr_takes();
    return need <= left;
}

/* ---- the look through a big file */
struct scan {
    uint32_t cost;                        /* elements, attributes and texts so far */
    uint32_t end, end_cost;               /* where the last <cell> ended (0: the file's start) */
    uint32_t run, run_cost;               /* the run of <cell>s not in the list yet: its start, what it takes */
    uint32_t limit, room;                 /* a run's, one <cell>'s */
    uint8_t cells, in_run, gap;           /* gap: something other than blanks since the last <cell> */
};

static int add(struct big *b, uint32_t at, uint32_t end, uint32_t cost, uint32_t first)
{
    if (b->n == b->cap)
        return SL_E_ROOM;
    struct piece *p = &b->p[b->n++];
    p->at = at;
    p->bytes = (end - at) | first;
    p->cost = cost;
    return SL_OK;
}

/* the run so far into the list (the first one is the first document's) */
static int flush(struct big *b, struct scan *s)
{
    if (!s->in_run)
        return SL_OK;
    s->in_run = 0;
    uint32_t first = s->cells ? 0u : FIRST;
    s->cells = 1;
    return add(b, s->run, s->end, s->run_cost, first);
}

/* a <cell> from `at` (the cost before it) to `end` */
static int cell(struct big *b, struct scan *s, uint32_t at, uint32_t before, uint32_t end)
{
    uint32_t cost = s->cost - before + 2u * (end - at);
    int r = SL_OK;
    if (whole(cost) > s->room)
        return SL_E_ROOM;
    if (s->gap || !s->end) {                              /* what stands before it: for the first document */
        r = flush(b, s);
        if (r == SL_OK)
            r = add(b, s->end, at, before - s->end_cost + 2u * (at - s->end), FIRST);
    } else if (s->in_run && whole(s->run_cost + cost) > s->limit)
        r = flush(b, s);
    if (!s->in_run) {
        s->in_run = 1;
        s->run = at;
        s->run_cost = 0;
    }
    s->run_cost += cost + 2u * (at - s->end);             /* (the blanks between two) */
    s->end = end;
    s->end_cost = s->cost;
    s->gap = 0;
    return r;
}

static int is(const char *a, const char *b)
{
    while (*a && *a == *b)
        a++, b++;
    return *a == *b;
}

/* The tags as stock's tinyxml2 takes them: "<?" to "?>", "<!--" to "-->", "<![CDATA[" to "]]>", any other "<!" to ">"; what
   stands in quotes in a tag is no tag; one that ends in "/>" closes itself. The <cell>s are the ones the loader's loop
   finds: in the first <session> of the first <document>. What the parser would refuse is found by the parser: here only
   what would put a <cell> in the wrong place */
enum { TEXT, LT, NAME, TAG, CLOSE, PI, BANG, COMMENT, CDATA, OTHER };
static __attribute__((optimize("O2"))) int scan(struct big *b, uint8_t *fil, uint32_t size, uint32_t free_now)
{
    static const char opens[2][8] = {"--", "[CDATA["};
    static const char path[3][9] = {"document", "session", "cell"};
    struct scan s;
    uint32_t st = TEXT, quote = 0, last = 0, nn = 0, lt = 0, lt_cost = 0, cell_at = 0, cell_cost = 0;
    int depth = 0, match = 0, seen = 0, in = 0;            /* match: how many of path[] are open; seen: were (a bit each) */
    uint8_t *buf = DISK_BUF;
    char name[10];
    s.cost = s.end = s.end_cost = s.run = s.run_cost = 0;
    s.cells = s.in_run = s.gap = 0;
    s.room = free_now;
    s.limit = PIECE < free_now / 2u ? PIECE : free_now / 2u;
    for (uint32_t base = 0, n; base < size; base += n) {
        n = 0;
        fw_wdg(WDG_STAMPS);
        if (fw_f_read(fil, buf, DISK_BUF_SIZE, &n) || !n || n > size - base)
            return SL_E_CARD;
        for (uint32_t i = 0, w = 0; i < n; i++) {
            w = i & 3u ? w >> 8 : *(const uint32_t *)(const void *)(buf + i);     /* (not cached: a word at a time) */
            uint32_t ch = w & 0xffu;
            if (quote) {
                if (ch == quote)
                    quote = 0;
                continue;
            }
            if (ch > '>' && st == TAG) {                   /* (letters: most of a project) */
                last = ch;
                continue;
            }
            switch (st) {
            case TEXT:
                if (ch == '<') {
                    s.cost += last ? TEXT_BYTES : 0u;
                    lt = base + i;
                    lt_cost = s.cost;
                    st = LT;
                } else if (ch > ' ') {
                    last = 1;                              /* something is written since the tag */
                    s.gap |= !in;
                }
                break;
            case LT:
                st = ch == '/' ? CLOSE : ch == '?' ? PI : ch == '!' ? BANG : NAME;
                s.cost += st == CLOSE ? 0u : NODE_BYTES;
                last = nn = 0;
                if (st != NAME)
                    break;
                /* fall through */
            case NAME:
                if (ch > ' ' && ch != '/' && ch != '>') {
                    if (nn < 9u)
                        name[nn++] = (char)ch;
                    break;
                }
                name[nn] = 0;
                if (depth == match && match < 3 && !in && !(seen >> match & 1) && is(name, path[match])) {
                    if (match == 2) {
                        in = 1;
                        cell_at = lt;
                        cell_cost = lt_cost;
                    } else {
                        seen |= 1 << match;
                        match++;                           /* (closed at once: below) */
                    }
                } else
                    s.gap |= !in;
                st = TAG;
                /* fall through */
            case TAG:
            case CLOSE:
                if (ch == '>') {
                    if (st == CLOSE)
                        depth--;
                    else if (last != '/')
                        depth++;
                    if (depth < 0 || depth > DEPTH_MAX)
                        return SL_E_BAD;
                    if (in && depth == 2) {
                        in = 0;
                        int r = cell(b, &s, cell_at, cell_cost, base + i + 1u);
                        if (r != SL_OK)
                            return r;
                    } else if (match > depth && !in)
                        match = depth;
                    st = TEXT;
                    last = 0;
                    break;
                }
                if (ch == '<')
                    return SL_E_BAD;
                if (st == TAG && (ch == '"' || ch == '\''))
                    quote = ch;
                else if (ch == '=')
                    s.cost += ATTR_BYTES;
                last = ch;
                break;
            case PI:
                if (ch == '>' && last == '?') {
                    st = TEXT;
                    last = 0;
                    s.gap |= !in;
                } else
                    last = ch;
                break;
            case BANG:                                     /* nn: how much of last - 1's opening was there */
                if (!nn)
                    last = ch == '-' ? 1u : 2u;
                if (ch == (uint8_t)opens[last - 1u][nn]) {
                    if (!opens[last - 1u][++nn]) {
                        st = last == 1u ? COMMENT : CDATA;
                        nn = last = 0;
                    }
                    break;
                }
                st = OTHER;
                /* fall through */
            case OTHER:
                if (ch == '>') {
                    st = TEXT;
                    last = 0;
                    s.gap |= !in;
                }
                break;
            default:                                       /* COMMENT, CDATA: two of these, then a '>' */
                if (ch == '>' && nn >= 2u) {
                    st = TEXT;
                    last = 0;
                    s.gap |= !in;
                } else
                    nn = ch == (st == COMMENT ? '-' : ']') ? nn + 1u : 0u;
                break;
            }
        }
    }
    if (st != TEXT || quote || depth)
        return SL_E_BAD;
    if (!s.end)
        return SL_E_ROOM;                                  /* no <cell>: nothing to part */
    int r = flush(b, &s);
    return r == SL_OK ? add(b, s.end, size, s.cost - s.end_cost + 2u * (size - s.end), FIRST) : r;
}

/* ---- the pieces */
/* bytes at .. at + n of the file -> to. Through stock's own buffer: the SD's DMA fills whole sectors straight where FatFs is
   asked to put them, at an address without low bits, in memory that is not cached; read from there a word at a time */
static __attribute__((optimize("O2"))) int bring(uint8_t *fil, uint32_t at, uint32_t n, char *to)
{
    uint32_t skip = at & (SECTOR - 1u), most = DISK_BUF_SIZE & ~(SECTOR - 1u), got = 0;
    uint8_t *buf = DISK_BUF;
    if (n && fw_f_lseek(fil, at - skip))
        return SL_E_CARD;
    while (n) {
        uint32_t c = n + skip > most ? most : n + skip;
        fw_wdg(WDG_STAMPS);
        if (fw_f_read(fil, buf, c, &got) || got != c)
            return SL_E_CARD;
        for (uint32_t i = skip; i < c;) {
            uint32_t w = *(const uint32_t *)(const void *)(buf + (i & ~3u));
            if (c - i >= 4u && !((i | (uint32_t)to) & 3u)) {
                *(uint32_t *)(void *)to = w;               /* (nearly all: parse() starts a run where its file does) */
                to += 4;
                i += 4;
                continue;
            }
            *to++ = (char)(w >> 8u * (i & 3u));
            i++;
        }
        n -= c - skip;
        skip = 0;
    }
    return SL_OK;
}

/* the first document (first 1: every part of it, wherever it stands), or the next run of <cell>s. SL_OK: parsed */
static int parse(struct big *b, uint8_t *doc, int first)
{
    uint8_t *fil = FIL_PTR;
    uint32_t bytes = 0, cost = 0, i, to = first ? b->n : b->k + 1u;
    for (i = b->k; i < to; i++)
        if (!first || (b->p[i].bytes & FIRST)) {
            bytes += b->p[i].bytes & ~FIRST;
            cost += b->p[i].cost;
        }
    if (whole(cost) > room())
        return SL_E_ROOM;
    char *text = fw_halloc(bytes + 4u);
    uint32_t at = 0;
    for (uint32_t skip = first ? 0u : b->p[b->k].at & 3u; at < skip;)
        text[at++] = ' ';                                  /* the run's words are the file's (bring) */
    int r = SL_OK;
    for (i = b->k; i < to && r == SL_OK; i++)
        if (!first || (b->p[i].bytes & FIRST)) {
            uint32_t n = b->p[i].bytes & ~FIRST;
            r = bring(fil, b->p[i].at, n, text + at);
            at += n;
        }
    text[at] = 0;
    if (r == SL_OK) {
        fw_wdg(WDG_STAMPS);
        if (fw_doc_parse(doc, text, at))
            r = SL_E_BAD;
    }
    fw_hfree(text);
    return r;
}

static void *link(uint8_t *doc, struct big *b)
{
    *(struct big **)(void *)(doc + DOC_ERR1) = b;
    return b;
}

/* why not, for the GUI: of the project that was asked for (the first to fail), not of those stock tries after it. 0: it is
   there after all */
static void note(int why)
{
    uint8_t *j = j3_block_b2();
    if (!j)
        return;
    if (!why)
        CLEAR(NOTE(j), N_WHY);
    else if (!(*NOTE(j) & N_WHY))
        SET(NOTE(j), (uint32_t)why);
}

/* the k-th file of a name: " 2" after it, " 3" ... -> where the text ends */
static uint32_t number(char *to, uint32_t at, uint32_t k)
{
    if (k > 1u) {
        to[at++] = ' ';
        if (k > 9u)
            to[at++] = (char)('0' + k / 10u);
        to[at++] = (char)('0' + k % 10u);
    }
    to[at] = 0;
    return at;
}

static int same(const char *a, const char *b)
{
    while (*a && *a == *b)
        a++, b++;
    return *a == *b;
}

/* a project's own file, PROJECT\preset.xml; else the older place of it, PROJECT.xml, which stock tries second */
static int preset(const char *path)
{
    static const char name[] = "preset.xml";
    uint32_t n = 0, i = sizeof name - 1u;
    while (path[n])
        n++;
    if (n < i)
        return 0;
    while (i && path[n - 1u] == name[i - 1u])
        n--, i--;
    return !i;
}

/* the file is open. 1: the first document is there, the rest follows. 0: it cannot be read, and nothing is left behind */
static int in_pieces(uint8_t *fil, uint8_t *doc, uint32_t size)
{
    uint32_t cap = size / 2048u + 16u, bytes = sizeof(struct big) + cap * sizeof(struct piece);
    int r = SL_E_ROOM;
    if (size < FIRST && room() > bytes + POOLS_BYTES + 2u * ROOM_AFTER) {
        struct big *b = fw_halloc(bytes);
        b->magic = MAGIC;
        b->n = b->k = 0;
        b->cap = cap;
        r = fw_f_lseek(fil, 0) ? SL_E_CARD : scan(b, fil, size, room());
        if (r == SL_OK)
            r = parse(b, doc, 1);
        if (r == SL_OK) {
            link(doc, b);
            return 1;
        }
        fw_hfree(b);
    }
    note(r);
    return 0;
}

/* patches/bigproj.py: the loader's "read and parse the file" */
int bp_open_b2(const char *path, uint8_t *buf, uint32_t bytes, uint8_t *doc)
{
    uint8_t *fil = FIL_PTR;
    if (!fil)
        return 0;
    fw_memset(fil, 0, FIL_BYTES);
    if (fw_f_open(fil, path, FA_READ))
        return 0;
    uint32_t size = FIL_SIZE(fil), left = room(), at = 0, all = 0;
    int r = 0, big = size > left / 2u || 2u * size + POOLS_BYTES + ROOM_AFTER > left;
    if (!big) {                                            /* FUN_080971cc's own calls, but for the look at the text */
        char *text = fw_halloc(size + 1u);
        while (at < size) {
            uint32_t n = 0;
            if (!fw_f_read(fil, buf, bytes, &n)) {
                fw_memcpy(text + at, buf, n);
                all += n;
            }
            at += bytes;
        }
        if (all == size) {
            if (!fits(text, size, left))                   /* (its end is a 0 now) */
                big = 1;
            else {
                r = !fw_doc_parse(doc, text, size);
                if (!r)
                    note(SL_E_BAD);
            }
        } else
            note(SL_E_CARD);
        fw_hfree(text);
    }
    if (big && in_pieces(fil, doc, size))
        big = 2;                                           /* the file stays open until the last piece */
    else
        fw_f_close(fil);
    if (big == 2)
        r = 1;
    if (r && !preset(path))
        note(0);
    return r;
}

/* ... and its loop's "the next <cell>" */
void *bp_next_b2(uint8_t *el, const char *name)
{
    uint8_t *doc = *(uint8_t **)(void *)(el + EL_DOC);
    void *next = fw_next(el, name);
    struct big *b = *(struct big **)(void *)(doc + DOC_ERR1);
    if (next || !b || b->magic != MAGIC)
        return next;
    int r = SL_OK;
    while (b->k < b->n && (b->p[b->k].bytes & FIRST))
        b->k++;
    if (b->k < b->n) {
        fw_doc_end(doc);                                   /* everything of it goes back to the heap */
        fw_doc(doc, 1, 0);
        r = parse(b, doc, 0);
        if (r == SL_OK) {
            b->k++;
            next = fw_child(doc, name);
            if (next) {
                link(doc, b);
                return next;
            }
            r = SL_E_BAD;
        }
        *(uint32_t *)(void *)(doc - DOC_IN_FRAME + FRAME_RESULT) = 0;      /* the loader's answer: not read */
        note(r);
        lr_unload();                                       /* the takes of the cells it had read: their lanes, for the
                                                              project stock reads next in this same command */
    }
    link(doc, 0);
    fw_f_close(FIL_PTR);
    b->magic = 0;
    fw_hfree(b);
    return 0;
}

/* 0x15 is about to write `name`'s preset.xml: a file that is there gets another name. 1: nothing is in the way any more */
static int out_of_the_way(uint8_t *mgr, uint8_t *j, const char *name)
{
    char path[256], to[256];
    fw_preset_path(path, mgr, name);
    int fr = fw_f_stat(path, 0);
    uint32_t n = 0;
    while (path[n])
        n++;
    if (fr == FR_OK && n > 4u && n < sizeof to - 4u) {
        uint32_t k = 0;
        do {
            k++;
            fw_wdg(WDG_STAMPS);
            uint32_t at = 0;
            for (; at < n - 4u; at++)                      /* (".xml") */
                to[at] = path[at];
            at = number(to, at, k);
            for (const char *p = ".old"; (to[at] = *p); p++)
                at++;
            fr = fw_f_rename(path, to);
        } while (fr == FR_EXIST && k < KEPT_MAX);
        if (fr == FR_OK) {
            if (j) {
                CLEAR(NOTE(j), N_KEPT);
                SET(NOTE(j), k << 8);
            }
            return 1;
        }
        fr = fw_f_stat(path, 0);
    }
    return fr == FR_NO_FILE || fr == FR_NO_PATH;           /* (any other answer: it may be there) */
}

/* ---- wavetable_b2.c: the disk task's file command step, after everything of the mod's let it run: stock's */
void bp_step(uint8_t *mgr, uint8_t *j)
{
    volatile uint32_t *rd = (volatile uint32_t *)(void *)(mgr + 0x120), *wr = (volatile uint32_t *)(void *)(mgr + 0x124),
                      *sent = (volatile uint32_t *)(void *)(mgr + 0x2ac);
    uint32_t r = *rd, s = *sent;
    if (r == *wr)
        return;                                            /* nothing is asked for: stock's step looks no further. (Not called:
                                                              what is asked for from here on is looked at first, too) */
    const uint8_t *q = mgr + 0x20 + (r & 15u) * 16u, *a = mgr + 0x128 + (s & 15u) * 0x18u;
    uint32_t cmd = q[4], own = 0;
    void *fil = FIL_PTR;
    if (cmd == CMD_NEW) {
        const char *name = fw_cstr(q + 8);
        own = same(name, NEW_PRESET);
        if (!(own && j && *NOTE(j) & N_OWN) && !out_of_the_way(mgr, j, name)) {
            FIL_PTR = 0;
            own = 0;
        }
    }
    fw_file_step(mgr);
    FIL_PTR = fil;
    if (mgr[0x14] == CMD_PACK && *sent == s) {             /* the project could not be read: stock says nothing, and the
                                                              screens wait for ever. "Failed", as stock says it elsewhere */
        uint8_t *to = mgr + 0x128 + (s & 15u) * 0x18u;
        to[0] = 0x26;
        *(uint32_t *)(void *)(to + 8) = 0;
        *(uint32_t *)(void *)(to + 12) = 0;
        *(uint32_t *)(void *)(to + 16) = 1;
        fw_count(sent);
    }
    if (!j)
        return;
    uint32_t *n = NOTE(j);
    if (own)
        SET(n, N_OWN);
    else if (*n & N_OWN && cmd != CMD_NEW && cmd != CMD_LAST && !(cmd == CMD_LOAD && *sent != s && a[0] == 3u && !a[0x10]))
        CLEAR(n, N_OWN);
    if (cmd - CMD_LOAD < 3u && *n & (N_WHY | N_KEPT) && !sl_tell())
        CLEAR(n, ~N_OWN);                                  /* no room for a message: as stock, nothing is said */
}

/* GUI, each frame from the command's end on, until it answers 1 (saveload.c sl_frame) */
int bp_frame(void)
{
    static const char *const text[] = {[SL_E_ROOM] = "Not enough free memory", [SL_E_CARD] = "Card error",
                                       [SL_E_BAD] = "Not a valid project"};
    uint8_t *j = j3_block_b2();
    if (!j)
        return 1;
    uint32_t *n = NOTE(j), v = __atomic_add_fetch(n, N_WAIT, __ATOMIC_SEQ_CST), why = v & N_WHY, k = (v & N_KEPT) >> 8;
    v /= N_WAIT;
    if (v < 10u)                                           /* its answer has just come */
        return 0;
    char more[64];
    uint32_t at = 0;
    if (why < sizeof text / sizeof text[0] && text[why])
        for (const char *p = text[why]; *p; p++)
            more[at++] = *p;
    if (k) {
        for (const char *p = "\nKept as preset"; *p; p++)
            if (at || *p != '\n')
                more[at++] = *p;
        at = number(more, at, k);
        for (const char *p = ".old"; *p; p++)
            more[at++] = *p;
    }
    more[at] = 0;
    if ((why || k) && !slu_tell(why ? "Project not loaded" : "A project was there", more) && v <= 600u)
        return 0;
    CLEAR(n, ~N_OWN);
    return 1;
}
