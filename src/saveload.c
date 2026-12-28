/*
 * .clip and .seq files: one request at a time, from the buttons to the card and back (saveload.h). Original 1010music
 * Blackbox, firmware 3.1.9. Flash bank 2: stock at fixed addresses, no memset / memcpy.
 *
 * THE WAY OF A REQUEST (struct core's `phase`, one owner in each):
 *   P_IDLE    nobody. sl_save / sl_load take it (GUI) -> P_DISK
 *   P_DISK    the disk task. SL_CMD is in its queue (the strings in the slot, as stock's commands) and stays at the head
 *             until it is done: one file name tried a pass (a save's own, each WAV of a .clip), so the streamer's reads
 *             are served between two of them. The file is written, or read and checked -> P_DONE, or P_READ for a file
 *             that was read
 *   P_READ    the GUI's next frame calls cf_begin / sf_begin (-> P_BEGIN meanwhile); a project load, Pack or Clean that
 *             comes first takes it away (sl_fileop -> P_DROP -> P_DONE)
 *   P_DONE    how it ended waits for sl_result -> P_IDLE
 * A load that has begun but not ended (the pad's bar, the sequence's loop start) leaves `phase` for its own row wait[]:
 * others may be saved and loaded meanwhile, another load of the same kind may not.
 *
 * STOCK'S SIDE. The queue (FUN_08092f5c pops it, e.g. FUN_08090e84 pushes): 16 slots of 16 bytes at mgr + 0x20 {word,
 * u8 kind, u8 flag, string, string}, read count mgr + 0x120, write count mgr + 0x124; the answers mgr + 0x128, counts
 * 0x2a8 / 0x2ac. Only the GUI task pushes, only the disk task pops.
 *
 * THE LOAD BLOCK (*(mgr + 0x2bc), clipfile.c's scratch) belongs to a project load (0x22), Pack (0x23) and Clean (0x24)
 * from their push to the answer 3 ("loaded"), which the GUI copies from it: nothing starts while one is queued, runs, or
 * its answer waits (big_next). The other way round, sl_fileop holds such a command until cf_cancel / sf_cancel let go.
 *
 * THE FILE. The shared FIL (*0x24020084), not one of ours, for the writing: stock uses it in the disk task only, inside
 * one command (the four functions that have its address: 0x08096ad8's reader, 0x0809709c, 0x08097148, 0x080971cc), and
 * a long LIVE REC take goes straight to it (liverec_xml.c free_name). Stock's Print throws f_write's result away, so the
 * printer prints into memory (FIL 0, as stock's settings save) and sl_put sends that on, every count looked at, through
 * stock's own disk buffer (mgr + 0x2b0, 0xc400 bytes in the uncached region at 0x24070000: the SD's DMA reads it whole).
 * A sector's bytes keep their place in a sector of the buffer, so the DMA always starts at a word (its address
 * register has no low bits). A cut file is deleted.
 */
#include <stdint.h>
#include "saveload.h"
#include "wt_voice.h"

#define FN(a) ((a) | 1u)
#define MGR ((uint8_t *)0x2401f508u)                      /* the disk task's file command object */
#define FIL_PTR (*(void *volatile *)0x24020084u)
#define HEAP_TOP (*(const volatile uint32_t *)0x24000088u)
#define PERM_LOW (*(const volatile uint32_t *)0x2400008cu)
#define fw_perm ((void *(*)(uint32_t, int))FN(0x0804436c))        /* permanent memory, NOT cleared; never fails: it hangs */
#define fw_hfree ((void (*)(void *))FN(0x08044470))
#define fw_str_set ((void (*)(void *, const char *))FN(0x0804607c))    /* a string object <- at most 255 characters */
#define fw_cstr ((const char *(*)(const void *))FN(0x080460ba))
#define fw_count ((void (*)(volatile uint32_t *))FN(0x08040bac))       /* dmb, then + 1 */
#define fw_wake ((void (*)(void *))FN(0x080711e0))                     /* the disk task's queue: look now */
#define ENGINE ((void *)0x2400a9c0u)
#define fw_wdg_stamp ((void (*)(void *))FN(0x080469c4))
#define WDG_STAMPS ((void *)0x2400a584u)
#define fw_memcpy ((void (*)(void *, const void *, uint32_t))FN(0x080c8d0c))
#define fw_memset ((void (*)(void *, int, uint32_t))FN(0x080c8d5e))
/* FatFs */
#define fw_f_open ((int (*)(void *, const char *, int))FN(0x08086534))
#define fw_f_read ((int (*)(void *, void *, uint32_t, uint32_t *))FN(0x08086866))
#define fw_f_write ((int (*)(void *, const void *, uint32_t, uint32_t *))FN(0x08086a06))
#define fw_f_close ((int (*)(void *))FN(0x08086d76))
#define fw_f_stat ((int (*)(const char *, void *))FN(0x0808724a))
#define fw_f_unlink ((int (*)(const char *))FN(0x0808748e))
#define fw_f_mkdir ((int (*)(const char *))FN(0x08087558))
#define fw_card ((void (*)(void *))FN(0x08042c90))        /* the card looked at, mounted again if it does not answer: what
                                                             the file browser's listing does first (FUN_080913d4) */
#define CARD ((void *)0x240021a4u)
#define FIL_BYTES 0x58u
#define FIL_SIZE(f) ((const uint32_t *)((const uint8_t *)(f) + 0x10))  /* 64 bits */
#define FIL_POS(f) (*(const uint32_t *)((const uint8_t *)(f) + 0x38))
#define FIL_ERR(f) (((const uint8_t *)(f))[0x31])
enum { FR_OK, FR_NO_PATH = 5, FR_DENIED = 7, FR_EXIST = 8 };
#define FA_READ 1
#define FA_NEW (4 | 2)                                    /* FA_CREATE_NEW | FA_WRITE */
/* stock's XMLPrinter and its strings (savexml.inc) */
#define PRN_BYTES 0x2f4u
#define fw_printer ((void (*)(void *, void *, int, int))FN(0x0804b148))
#define fw_print ((void (*)(void *, const char *, ...))FN(0x0804b1c4))
#define STR(a) ((const char *)(a))

#define RD (*(volatile uint32_t *)(MGR + 0x120))
#define WR (*(volatile uint32_t *)(MGR + 0x124))
#define SLOT(i) (MGR + 0x20u + ((i) & 15u) * 16u)
#define DMB() __asm__ volatile("dmb" ::: "memory")

enum { P_IDLE, P_DISK, P_READ, P_BEGIN, P_DROP, P_DONE };
#define NAME_KEPT 72u
struct core {
    uint8_t phase;
    uint8_t run;                 /* disk: stock's command kind that runs now (0 none) */
    uint8_t made, mounted;       /* disk: the folder was made, the card looked at again, for this request */
    uint16_t n;                  /* disk: a save's number after the name (0: the name alone); a .clip's: cf_read's pass */
    uint16_t _r;
    uint32_t need;               /* disk: the room a .clip's parser takes (look) */
    struct sl_res res;           /* the request, and how it ended */
    struct {
        uint8_t on;              /* 1 waiting, 2 ended */
        uint8_t status;
        uint16_t id;
        char name[NAME_KEPT];    /* the file's (cut) */
    } wait[2];                   /* SL_K_* */
};
_Static_assert(sizeof(struct core) <= SL_UI - SL_CORE, "saveload.h gives saveload.c SL_CORE .. SL_UI");
#define CORE(st) ((struct core *)((st) + SL_CORE))

uint8_t *j3_block_b2(void);

/* ---- the state */
#define ROOM_LEFT 0x10000u       /* left free after a permanent take, as seqclip_b2.c and wt_voice.c leave it */

/* permanent memory, zeroed: stock's allocator hands it out as the power-on left it, which is noise */
void *sl_perm(uint32_t bytes)
{
    volatile uint32_t *m = fw_perm(bytes, 1);
    for (uint32_t i = 0; i < bytes / 4u; i++)
        m[i] = 0;
    DMB();
    return (void *)m;
}

uint8_t *sl_state(int take)
{
    uint8_t *j = j3_block_b2();
    if (!j)
        return 0;
    uint8_t **at = (uint8_t **)(j + J3_SL);
    if (*at || !take)
        return *at;
    /* a file command that uses the heap runs (wt_voice.c's `hold`): it may need all of it. The next press */
    if (*(const volatile uint8_t *)(j + J3_WT + WTA_HEAP) || HEAP_TOP - PERM_LOW < SL_BYTES + ROOM_LEFT)
        return 0;
    uint8_t *st = sl_perm(SL_BYTES);
    *at = st;
    return st;
}

static struct core *core(void)
{
    uint8_t *st = sl_state(0);
    return st ? CORE(st) : 0;
}

/* phase `from` -> `to`, for the two hands that may both want it (GUI and disk task). 1 = it was ours to change */
static int turn(struct core *c, unsigned from, unsigned to)
{
    uint8_t was = (uint8_t)from;
    return __atomic_compare_exchange_n(&c->phase, &was, (uint8_t)to, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
}

static void ended(struct core *c, unsigned status)
{
    c->res.status = (uint8_t)status;
    DMB();
    c->phase = P_DONE;
}

/* ---- strings */
static unsigned len(const char *s)
{
    unsigned n = 0;
    while (s[n])
        n++;
    return n;
}

static unsigned put_str(char *to, unsigned at, unsigned room, const char *s)
{
    while (*s && at + 1u < room)
        to[at++] = *s++;
    to[at] = 0;
    return at;
}

static const char *base_name(const char *path)
{
    const char *b = path;
    for (; *path; path++)
        if (*path == '\\' || *path == '/' || *path == ':')
            b = path + 1;
    return b;
}

static const char *ext_of(unsigned kind)
{
    return kind == SL_K_CLIP ? ".clip" : ".seq";
}

#define STEM_MAX 31u             /* the keyboard's */
/* stem " n" ext, the number kept and the stem cut for it. What the card cannot store goes: the characters FatFs refuses
   become '_', blanks at both ends are left out; nothing left: "untitled", as stock's Save As */
static void file_name(char out[STEM_MAX + 8u], unsigned kind, const char *stem, unsigned n)
{
    char num[8], *p = num + sizeof num;
    *--p = 0;
    if (n) {
        do
            *--p = (char)('0' + n % 10u);
        while (n /= 10u);
        *--p = ' ';
    }
    unsigned room = STEM_MAX - len(p), at = 0;
    while (*stem == ' ')
        stem++;
    if (!*stem)
        stem = "untitled";
    for (; *stem && at < room; stem++) {
        char ch = *stem;
        for (const char *b = "\"*/:<>?\\|\x7f"; *b; b++)
            if (ch == *b)
                ch = '_';
        out[at++] = (uint8_t)ch < 0x20u ? '_' : ch;
    }
    while (at > 1u && out[at - 1u] == ' ')
        at--;
    at = put_str(out, at, STEM_MAX + 8u, p);
    put_str(out, at, STEM_MAX + 8u, ext_of(kind));
}

/* ---- the queue, GUI task */
static int is_big(unsigned cmd)
{
    return cmd - 0x22u <= 2u;     /* project load, Pack, Clean */
}

/* one of those is queued, runs, or its "loaded" waits to be copied. In this order: the disk task marks a command as
   running before it takes it out of the queue, and has queued its answer before that mark goes */
static int big_next(const struct core *c)
{
    for (uint32_t r = RD, w = WR; r != w; r++)
        if (is_big(((const volatile uint8_t *)SLOT(r))[4]))
            return 1;
    DMB();
    if (is_big(*(const volatile uint8_t *)&c->run))
        return 1;
    DMB();
    for (uint32_t r = *(volatile uint32_t *)(MGR + 0x2a8), w = *(volatile uint32_t *)(MGR + 0x2ac); r != w; r++)
        if (*(const volatile uint8_t *)(MGR + 0x128u + (r & 15u) * 0x18u) == 3u)
            return 1;
    return 0;
}

static void push(const char *a, const char *b)
{
    uint8_t *s = SLOT(WR);
    *(uint32_t *)s = 0;
    s[4] = SL_CMD;
    s[5] = 0;
    fw_str_set(s + 8, a);
    fw_str_set(s + 12, b);
    fw_count(&WR);
    fw_wake(ENGINE);
}

/* may a request start? SL_OK, with the core */
static int start(struct core **pc, unsigned kind)
{
    uint8_t *st = sl_state(1);
    if (!st)
        return HEAP_TOP - PERM_LOW < SL_BYTES + ROOM_LEFT ? SL_E_ROOM : SL_E_BUSY;
    struct core *c = *pc = CORE(st);
    if (kind > SL_K_SEQ || c->phase != P_IDLE || WR - RD > 12u || big_next(c))
        return SL_E_BUSY;
    return SL_OK;
}

static int go(struct core *c, unsigned kind, unsigned op, unsigned id, const char *a, const char *b)
{
    c->made = c->mounted = 0;
    c->n = 0;
    c->res.kind = (uint8_t)kind;
    c->res.op = (uint8_t)op;
    c->res.id = (uint16_t)id;
    c->res.more = 0;
    c->res.name[0] = 0;
    c->res.status = SL_WAIT;
    DMB();
    c->phase = P_DISK;
    push(a, b);
    return SL_WAIT;
}

int sl_save(unsigned kind, unsigned id, const char *folder, const char *stem)
{
    struct core *c;
    int r = start(&c, kind);
    if (r != SL_OK)
        return r;
    if (!folder)
        folder = "";
    if (len(folder) + 1u + STEM_MAX + 5u > 255u)
        return SL_E_CARD;         /* stock's strings and FatFs end there */
    r = kind == SL_K_CLIP ? cf_snap(id) : sf_snap(id);
    return r == SL_OK ? go(c, kind, SL_SAVE, id, folder, stem ? stem : "") : r;
}

int sl_load(unsigned kind, unsigned id, const char *path)
{
    struct core *c;
    int r = start(&c, kind);
    if (r != SL_OK)
        return r;
    if (c->wait[kind].on)
        return SL_E_BUSY;         /* one waits for its start: its file is still in the holding place */
    if (!path || !path[0] || len(path) > 255u)
        return SL_E_CARD;
    if (kind == SL_K_SEQ && (r = sf_open()) != SL_OK)
        return r;
    return go(c, kind, SL_LOAD, id, path, "");
}

int sl_result(struct sl_res *r)
{
    struct core *c = core();
    if (!c)
        return 0;
    if (c->phase == P_DONE) {
        fw_memcpy(r, &c->res, sizeof *r);
        DMB();
        c->phase = P_IDLE;
        return 1;
    }
    for (unsigned k = 0; k < 2; k++)
        if (c->wait[k].on == 2) {
            r->kind = (uint8_t)k;
            r->op = SL_LOAD;
            r->status = c->wait[k].status;
            r->_r = 0;
            r->id = c->wait[k].id;
            r->more = 0;
            put_str(r->name, 0, sizeof r->name, c->wait[k].name);
            c->wait[k].on = 0;
            return 1;
        }
    return 0;
}

int sl_busy(void)
{
    const struct core *c = core();
    return c && c->phase != P_IDLE;
}

int sl_big(void)
{
    const struct core *c = core();
    return c && big_next(c);
}

int sl_waiting(unsigned kind, unsigned id)
{
    return kind == SL_K_CLIP ? cf_waiting(id) : sf_waiting(id);
}

static __attribute__((noinline)) void frame(struct core *c)
{
    for (unsigned k = 0; k < 2; k++)
        if (c->wait[k].on == 1) {
            int r = k == SL_K_CLIP ? cf_frame() : sf_frame();
            if (r != SL_WAIT) {
                c->wait[k].status = (uint8_t)r;
                c->wait[k].on = 2;
            }
        }
    if (c->phase != P_READ || big_next(c) || !turn(c, P_READ, P_BEGIN))
        return;                   /* (one of the three commands comes: sl_fileop ends this) */
    unsigned k = c->res.kind, id = c->res.id;
    int r = k == SL_K_CLIP ? cf_begin(id) : sf_begin(id);
    if (r != SL_WAIT) {
        ended(c, (unsigned)r);
        return;
    }
    c->wait[k].id = (uint16_t)id;
    put_str(c->wait[k].name, 0, NAME_KEPT, c->res.name);
    c->wait[k].on = 1;
    DMB();
    c->phase = P_IDLE;
}

void sl_frame(uint8_t *st)
{
    struct core *c = CORE(st);
    if (c->phase == P_READ || (c->wait[0].on | c->wait[1].on) & 1u)
        frame(c);
    if (st[SL_SEQ])
        sf_tick();
    slu_frame(st);
}

/* ---- disk task: the file */
struct sl_prn {
    uint32_t p[PRN_BYTES / 4];   /* stock's printer, printing into memory */
    uint32_t tag;                /* PRN_TAG: one of ours (fragxml.c hands any printer to sl_put) */
    uint8_t *buf;                /* stock's disk buffer */
    uint32_t size, at;           /* ... its bytes, and up to where it is filled: the file's position mod 512 below it */
    uint32_t from;
    uint8_t *fil;
    int bad;                     /* SL_OK, or how a write failed: nothing more is written */
};
#define PRN_TAG 0x4c534c50u

/* FatFs's answer to a write or a new entry -> ours */
static int said(int fr)
{
    return fr == FR_OK ? SL_OK : fr == FR_DENIED ? SL_E_FULL : SL_E_CARD;
}

static void out(struct sl_prn *s)
{
    uint32_t n = s->at - s->from, w = 0;
    if (n && !s->bad) {
        fw_wdg_stamp(WDG_STAMPS);
        s->bad = said(fw_f_write(s->fil, s->buf + s->from, n, &w));
        if (!s->bad && w != n)
            s->bad = SL_E_FULL;   /* FatFs says OK and writes less: no cluster left */
    }
    s->from = s->at = 0;
}

/* what the printer holds, on to the file. all: nothing is left behind, here either (a take is written straight to the
   file next, or it is the end) */
void sl_put(void *prn, int all)
{
    struct sl_prn *s = prn;
    if (s->tag != PRN_TAG)
        return;
    const uint8_t *t = (const uint8_t *)s->p[0xd4 / 4];   /* its text, a 0 after it; + 0xf0: its length, the 0 with it */
    uint32_t n = s->p[0xf0 / 4] - 1u;
    if (!s->from && !s->at)
        s->from = s->at = FIL_POS(s->fil) & 0x1ffu;
    while (n && !s->bad) {
        uint32_t k = s->size - s->at;
        if (k > n)
            k = n;
        fw_memcpy(s->buf + s->at, t, k);
        s->at += k;
        t += k;
        n -= k;
        if (s->at == s->size)
            out(s);
    }
    s->p[0xf0 / 4] = 1;
    *(uint8_t *)s->p[0xd4 / 4] = 0;
    if (all)
        out(s);
}

/* the open file's text, the printer closed after it. SL_OK, or how it failed */
static int write_text(uint8_t *fil, unsigned kind)
{
    struct sl_prn s;
    fw_printer(s.p, 0, 0, 0);
    s.tag = PRN_TAG;
    s.buf = *(uint8_t *const *)(MGR + 0x2b0);
    s.size = *(const uint32_t *)(MGR + 0x2b4) & ~0x1ffu;
    s.at = s.from = 0;
    s.fil = fil;
    s.bad = SL_OK;
    ((uint8_t *)s.p)[0x4c] = 1;                            /* as savexml.c: entities, the BOM, the declaration */
    fw_print(s.p, STR(0x080cf3e8), STR(0x080cffac));
    ((uint8_t *)s.p)[0x3c] = 0;
    fw_print(s.p, STR(0x080cb084), STR(0x080cafd8));
    fx_open(s.p, STR(0x080ceb50));                         /* <document><session version="2"> */
    fx_open(s.p, STR(0x080cf1b4));
    fx_int(s.p, STR(0x080cf1fc), 2);
    if (kind == SL_K_CLIP)
        cf_write(s.p);
    else
        sf_write(s.p);
    fx_close(s.p);
    fx_close(s.p);
    sl_put(s.p, 1);
    if (!s.bad && FIL_ERR(fil))
        s.bad = SL_E_CARD;
    if (s.p[0xd4 / 4] != (uint32_t)&s.p[0xd8 / 4])         /* ~XMLPrinter's two arrays */
        fw_hfree((void *)s.p[0xd4 / 4]);
    if (s.p[2] != (uint32_t)&s.p[3])
        fw_hfree((void *)s.p[2]);
    return s.bad;
}

/* the folder, every level of it that is missing */
static int make_folder(char *path, unsigned n)
{
    for (unsigned i = 1; i <= n; i++) {
        char was = path[i];
        if ((was != '\\' && was != '/' && i < n) || path[i - 1] == ':' || path[i - 1] == '\\' || path[i - 1] == '/')
            continue;
        path[i] = 0;
        int fr = fw_f_mkdir(path);
        path[i] = was;
        if (fr != FR_OK && fr != FR_EXIST)
            return said(fr);
    }
    return SL_OK;
}

#define ROOM_WRITE 0xc000u        /* the printer's array: one element's text (a take's name at most: 4 KB), doubled */

/* one name tried, and the file written if it was free. SL_WAIT: again next pass */
static int save_pass(struct core *c, const char *folder, const char *stem)
{
    char path[256], name[STEM_MAX + 8u];
    uint8_t *fil = FIL_PTR;
    if (!fil)
        return SL_E_CARD;
    if (HEAP_TOP - PERM_LOW < ROOM_WRITE)
        return SL_E_ROOM;
    file_name(name, c->res.kind, stem, c->n);
    unsigned n = put_str(path, 0, sizeof path, folder), at = n;
    if (n && path[n - 1u] != '\\' && path[n - 1u] != '/')
        at = put_str(path, n, sizeof path, "\\");
    put_str(path, at, sizeof path, name);
    fw_memset(fil, 0, FIL_BYTES);
    int fr = fw_f_open(fil, path, FA_NEW);
    if (fr == FR_NO_PATH && !c->made && n) {
        c->made = 1;
        int r = make_folder(path, n);
        return r == SL_OK ? SL_WAIT : r;
    }
    if (fr == FR_EXIST || (fr == FR_DENIED && !fw_f_stat(path, 0))) {   /* (a folder or a locked file of that name) */
        c->n = c->n ? (uint16_t)(c->n + 1u) : 2u;
        return c->n > 9999u ? SL_E_CARD : SL_WAIT;
    }
    if (fr != FR_OK && fr != FR_DENIED && !c->mounted) {
        c->mounted = 1;                                    /* the card was taken out and put back? once */
        fw_card(CARD);
        return SL_WAIT;
    }
    if (fr != FR_OK)
        return said(fr);
    int r = write_text(fil, c->res.kind);
    fr = fw_f_close(fil);
    if (r == SL_OK)
        r = said(fr);
    if (r != SL_OK)
        fw_f_unlink(path);
    put_str(c->res.name, 0, sizeof c->res.name, name);
    return r;
}

/* ---- disk task: a file looked at before its parser is let at it. The parser's allocator never fails, it hangs, and its
   elements nest on this task's stack */
#define NODE_BYTES 0x34u                 /* an element (or a comment, a declaration: less), stock's tinyxml2 */
#define TEXT_BYTES 0x30u
#define ATTR_BYTES 0x24u
#define POOLS_BYTES (5u * 0x1010u + 0x800u)  /* a block begun in each pool, the lists of blocks, the block headers */
#define ROOM_AFTER 0x4000u
#define DEPTH_MAX 16                     /* ours: 5 */

/* The tags as the parser takes them, or its depth is not the one counted here: what is between quotes in a tag is no tag, a
   "<?" goes on to its "?>", a closing tag that ends in "/>" closes nothing. What the writer never leaves in a file is
   refused where it could hide a tag: "<!" (a comment, a CDATA), a '<' inside a tag. *need: the room the parser takes */
static int look(const char *path, uint32_t *need)
{
    uint32_t fil[FIL_BYTES / 4], n = 0, nodes = 0, texts = 0, attrs = 0, last = 0;
    uint32_t tag = 0, quote = 0, text = 0;   /* in a tag: its first character ('<': it comes next); in a value: its quote;
                                                something was written since the last tag */
    uint8_t *buf = *(uint8_t *const *)(MGR + 0x2b0);
    int depth = 0, r = SL_OK;
    fw_memset(fil, 0, FIL_BYTES);
    if (fw_f_open(fil, path, FA_READ) != FR_OK)
        return SL_E_CARD;
    uint32_t size = FIL_SIZE(fil)[0], left = size;
    if (!size)
        r = SL_E_BAD;
    else if (FIL_SIZE(fil)[1] || size > 0x200000u)   /* (the room is 1 to 2 MB; no sum below can overflow) */
        r = SL_E_ROOM;
    while (r == SL_OK && left) {
        fw_wdg_stamp(WDG_STAMPS);
        if (fw_f_read(fil, buf, *(const uint32_t *)(MGR + 0x2b4), &n) || !n || n > left) {
            r = SL_E_CARD;
            break;
        }
        left -= n;
        for (uint32_t i = 0; i < n && r == SL_OK; i++) {
            uint32_t ch = buf[i];
            if (quote) {
                if (ch == quote)
                    quote = 0;
            } else if (!tag) {
                if (ch == '<') {
                    tag = ch;
                    nodes++;
                    texts += text;
                    text = 0;
                } else if (ch != ' ' && ch - '\t' > 4u)
                    text = 1;
            } else if (tag == '<') {
                tag = ch;
                last = 0;
                if (ch == '!' || ch == '<' || ch == '>')
                    r = SL_E_BAD;
            } else {
                if (ch == '<')
                    r = SL_E_BAD;
                else if (ch == '>' && (tag != '?' || last == '?')) {
                    if (tag == '/' && last != '/') {
                        depth--;
                        nodes--;
                    } else if (tag != '?' && last != '/')
                        depth++;
                    if (depth < 0 || depth > DEPTH_MAX)
                        r = SL_E_BAD;
                    tag = 0;
                } else if ((ch == '"' || ch == '\'') && tag != '?')
                    quote = ch;
                else if (ch == '=')
                    attrs++;
                last = ch;
            }
        }
    }
    fw_f_close(fil);
    if (r != SL_OK)
        return r;
    if (!nodes)
        return SL_E_BAD;
    n = nodes * NODE_BYTES + texts * TEXT_BYTES + attrs * ATTR_BYTES;
    n += (n >> 6) + 2u * size + POOLS_BYTES + ROOM_AFTER;       /* (the file twice: as read, and the parser's own) */
    *need = n;
    return HEAP_TOP - PERM_LOW < n ? SL_E_ROOM : SL_OK;
}

static int load_pass(struct core *c, const char *path)
{
    int seq = c->res.kind == SL_K_SEQ, r = SL_OK;
    if (seq)
        r = sf_read(path, &c->res);                        /* a pattern a pass */
    else if (!c->n)
        r = look(path, &c->need);
    else if (HEAP_TOP - PERM_LOW < c->need)                /* (its last pass parses again) */
        r = SL_E_ROOM;
    if (r == SL_E_CARD && !c->mounted) {
        c->mounted = 1;
        fw_card(CARD);
        return SL_WAIT;
    }
    if (r == SL_OK && !seq)
        r = cf_read(path, &c->res, &c->n);                 /* a WAV a pass */
    if (r != SL_WAIT && r != SL_E_WAV)
        put_str(c->res.name, 0, sizeof c->res.name, base_name(path));
    return r;
}

/* ---- disk task: before wt_fileop, each pass */
int sl_fileop(uint8_t *mgr)
{
    struct core *c = core();
    if (!c)
        return 0;
    c->run = 0;                   /* the command the last pass ran has returned, its answer queued */
    if (RD == WR || !is_big(((const volatile uint8_t *)SLOT(RD))[4]))
        return 0;
    (void)mgr;
    if (turn(c, P_READ, P_DROP))
        ended(c, SL_E_BUSY);
    int more = cf_cancel();
    more |= sf_cancel();
    return more || *(volatile uint8_t *)&c->phase == P_BEGIN;
}

/* ... and after it: the Wavetable's hold is on, no other task is in the heap */
int sl_cmd(uint8_t *mgr)
{
    struct core *c = core();
    (void)mgr;
    if (!c || RD == WR)
        return 0;
    uint8_t *s = SLOT(RD);
    if (s[4] != SL_CMD) {
        c->run = s[4];
        DMB();
        return 0;
    }
    if (c->phase == P_DISK) {
        int r = c->res.op == SL_SAVE ? save_pass(c, fw_cstr(s + 8), fw_cstr(s + 12)) : load_pass(c, fw_cstr(s + 8));
        if (r == SL_WAIT)
            return 1;             /* the command stays at the head: the next pass goes on */
        fw_count(&RD);
        if (r == SL_OK && c->res.op == SL_LOAD) {
            DMB();
            c->phase = P_READ;
        } else
            ended(c, (unsigned)r);
        return 1;
    }
    fw_count(&RD);
    return 1;
}
