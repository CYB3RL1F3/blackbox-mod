/*
 * LIVE REC: a take in preset.xml (liverec.h). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, disk task.
 *
 * A slot whose source is LREC is written <modsource ... src="lv<take>" .../>: savexml.c's modsources asks
 * sx_src_name, seqpage.c hands an LREC code here (lr_xml_name); the loader's two readers (0x08095b9a, 0x0809632c, in
 * FUN_08096ad8) ask sx_src_code, seqpage.c hands a name starting "lv" here (lr_xml_code). Without bank 2 stock's
 * fw_src_name has no name for an LREC code (no src attribute: the slot loads as none) and fw_src_code has no code for
 * "lv..." (the loader drops the slot, as it does any unknown name).
 *
 * <take> is "" (an LREC slot with no committed take, or no lane) or base64url (A-Z a-z 0-9 - _, no padding) of B:
 *   0x10 | loops, bind, varint len, varint start, varint count,
 *   count x {varint (pos - previous pos), varint zigzag(bits(h) - previous bits)}   (both previous start at 0),
 *   u16 LE: the sum of every byte before it.
 * Varints are LEB128 (at most 5 bytes). Event 0 is at pos 0; pos never goes down and stays below loops x len; h is the
 * exact float (its 32 bits), never Inf or NaN. The engine stops a capture before B passes LR_RAW_MAX, so the whole
 * attribute fits the pool's LR_XBUF.
 *
 * No heap in the save: XMLPrinter::PrintString (0x0804b6e8) prints a value through Print (0x0804b1c4) one run of plain
 * characters at a time, and Print takes the SDRAM heap for a run of 0x200 characters or more (0x0804b1ec ..
 * 0x0804b21c). A "'" after every LR_SEP_EVERY (448) base64 characters ends each run: PrintString writes it as &apos;
 * (an entity, not part of any run), so no run is longer than "lv" + 448. tinyxml2 gives the "'" back on load and the
 * decoder skips every one.
 *
 * The encoder writes into the pool's xbuf and never anywhere else; it reads only a committed take (lane->buf, count),
 * snapshots the lane's serial before and after, and encodes once more if a commit or a clear came in between (the audio
 * task preempts this one, so a commit is whole on either side of a read). The decoder writes into the fresh LR_LOADED
 * lane lr_lane_load gives (not bound yet: nothing plays it), using xbuf as scratch for B (the loader and the writer both
 * run on the disk task, never at once); any error leaves that lane empty. It reads the name up to its 0 and no further.
 *
 * 2.7, a FREE take (loops LR_LOOPS_FREE: REC to REC in blocks): B is
 *   0x20, mbind (u8: 0..15 a sequence, 16 the bar, 0xff none), varint mfrac (0..65535), varint T (its length in
 *   blocks, 1..2^30), varint count (1..LR_TAKE_MAX), then the events as above (pos below T), then the u16 sum.
 *   0x21 instead of 0x20: a KNOB take (loops LR_LOOPS_KNOB: Pitch, Start, Length, Loop Start / End, whose knob is an
 *   int of the engine's pad, not an entry of the sum): each event's 32 bits are that int (any value), not a float.
 * Its name fits xbuf ("lv", the "'" separators, the 0): written there as a 0x10 take is. Longer: written straight into
 * the preset file here, with stock's f_write (0x08086a06) on the FIL the writer prints through (*0x24020084; Print
 * holds nothing back: each run goes to f_write at once, 0x0804b216 / 0x0804b242), as ' src="lv' + base64 + '"' -
 * the bytes attr_str would write, no separators (no Print run) - through the disk task's own buffer; the name returned is 0 and
 * savexml.c's modsources writes no src of its own. While it reads, the take's buffer is pinned (lr_pin): a commit or a
 * Clear meanwhile leaves its events and chunks as they were until the pin goes. No heap. The decoder reads such a name
 * in two passes over its characters (the sum and the length, then the events into the buffer and the chunks it takes),
 * with no buffer of B. "lv." is a slot that waits for its REC press (LR_CODE_PEND): no lane until then.
 *
 * 2.13, a project that PACK reads is nobody's to play, and the open one may have all 16 lanes: its takes get none.
 * Each is kept as the text that it is, in the heap, and every write inside Pack (stock's own once it has moved samples,
 * scr_pack.c's once it has moved scripts) puts that text back as it was read. Clean writes nothing: it reads no take.
 */
#include <stdint.h>
#include "liverec/liverec.h"
#include "files/saveload.h"
#include "scripts/scr_load.h"
#include "wavetable/wt_voice.h"

#define LR_VERSION 0x10u
#define LR_VERSION_FREE 0x20u
#define LR_VERSION_KNOB 0x21u           /* a free take of a knob setting (an int: no float rule on its events) */
typedef int (*f_write_fn)(void *fil, const void *buf, unsigned n, unsigned *written);
#define fw_f_write ((f_write_fn)0x08086a07u)
#define FIL_PTR (*(void *volatile *)0x24020084u)   /* the FIL the preset writer prints through (savexml.c) */
#define FIL_POS(f) (*(const volatile uint32_t *)((const uint8_t *)(f) + 0x38))
#define DISK_BUF (*(char *const *)0x2401f7b8u)     /* the disk task's own buffer and its size (saveload.c): a command's to
                                                      use, and the save's own code does not */
#define DISK_BUF_SIZE (*(const uint32_t *)0x2401f7bcu)
#define LR_LEN_MAX (1u << 30)
#define LR_EXP 0x7f800000u      /* a float's exponent bits: all set = Inf or NaN */

typedef uint32_t u32_alias __attribute__((may_alias));
#define barrier() __asm__ volatile("" ::: "memory")

static const char *kept_name(uint32_t code);

static const char b64[65] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
static const char lv_none[] = "lv";

/* ---- the encoder: bytes of B in, base64 characters (and the separators) out ---- */
struct enc {
    char *o, *end;          /* the next character; the last place a character may go (the 0 goes there or before) */
    uint32_t acc;           /* bytes waiting for a group of three */
    unsigned nacc;          /* 0..2 */
    unsigned run;           /* base64 characters before the next "'" */
    unsigned raw;           /* bytes of B so far */
    uint32_t sum;
    int bad;
};

static void enc_c(struct enc *e, uint32_t v)
{
    if (!e->run) {
        if (e->o >= e->end) {
            e->bad = 1;
            return;
        }
        *e->o++ = '\'';
        e->run = LR_SEP_EVERY;
    }
    if (e->o >= e->end) {
        e->bad = 1;
        return;
    }
    *e->o++ = b64[v & 63u];
    e->run--;
}

static void enc_b(struct enc *e, uint32_t b)
{
    b &= 0xffu;
    e->sum += b;
    e->raw++;
    e->acc = e->acc << 8 | b;
    if (++e->nacc == 3) {
        enc_c(e, e->acc >> 18);
        enc_c(e, e->acc >> 12);
        enc_c(e, e->acc >> 6);
        enc_c(e, e->acc);
        e->acc = 0;
        e->nacc = 0;
    }
}

static void enc_v(struct enc *e, uint32_t v)
{
    while (v >= 0x80u) {
        enc_b(e, v | 0x80u);
        v >>= 7;
    }
    enc_b(e, v);
}

/* the committed take of lane l, or 0 if it has none or breaks a rule above (the slot is then written "lv") */
static const char *encode(struct lr_pool *p, const volatile struct lr_lane *l)
{
    uint32_t loops = l->loops, bind = l->bind, len = l->len, start = l->start, n = l->count, buf = l->buf;
    if (l->take != LR_TAKE || loops - 1u > 1u || bind > LR_BAR || !len || len > LR_LEN_MAX || start >= loops * len ||
        !n || n > LR_CAP || buf >= LR_BUFS)
        return 0;
    const volatile u32_alias *w = (const volatile u32_alias *)lr_buf(p, buf);
    struct enc e;
    e.o = p->xbuf;
    e.end = p->xbuf + LR_XBUF - 1u;
    e.acc = e.nacc = e.raw = e.sum = 0;
    e.run = LR_SEP_EVERY;
    e.bad = 0;
    *e.o++ = 'l';
    *e.o++ = 'v';
    enc_b(&e, LR_VERSION | loops);
    enc_b(&e, bind);
    enc_v(&e, len);
    enc_v(&e, start);
    enc_v(&e, n);
    uint32_t total = loops * len, pp = 0, pb = 0;
    for (uint32_t i = 0; i < n; i++, w += 2) {
        uint32_t pos = w[0], bits = w[1];
        if (pos < pp || pos >= total || (!i && pos) || (bits & LR_EXP) == LR_EXP)
            return 0;
        enc_v(&e, pos - pp);
        enc_v(&e, lr_zz((int32_t)(bits - pb)));
        pp = pos;
        pb = bits;
        if (e.bad || e.raw > LR_RAW_MAX - 2u)
            return 0;
    }
    uint32_t s = e.sum;
    enc_b(&e, s);
    enc_b(&e, s >> 8);
    if (e.nacc == 1) {
        enc_c(&e, e.acc >> 2);
        enc_c(&e, e.acc << 4);
    } else if (e.nacc == 2) {
        enc_c(&e, e.acc >> 10);
        enc_c(&e, e.acc >> 4);
        enc_c(&e, e.acc << 2);
    }
    if (e.bad)
        return 0;
    *e.o = 0;
    return p->xbuf;
}

/* ---- a free take (2.7) ---- */
struct fe {
    char *o, *beg, *end;    /* the next character; xbuf; the last place a character may go */
    uint32_t acc;
    unsigned nacc, run, mode;   /* mode 0: count only; 1: into xbuf ("'" every LR_SEP_EVERY); 2: streamed */
    uint32_t raw, sum;
    int bad;
    unsigned stage, i;      /* where fe_take is: 0 the header, 1 event i, 2 done */
    uint32_t pp, pb;        /* the event before */
};
#define FE_ROOM 32u         /* streamed: fe_take stops while xbuf has less room than an event's characters (<= 14) */

static inline __attribute__((always_inline)) void fe_put(struct fe *f, char c)
{
    if (f->o >= f->end) {
        f->bad = 1;
        return;
    }
    *f->o++ = c;
}

static inline __attribute__((always_inline)) void fe_c(struct fe *f, uint32_t v)
{
    if (f->mode == 1 && !f->run--) {
        fe_put(f, '\'');
        f->run = LR_SEP_EVERY - 1u;
    }
    fe_put(f, b64[v & 63u]);
}

static __attribute__((noinline)) void fe_b(struct fe *f, uint32_t b)
{
    b &= 0xffu;
    f->sum += b;
    f->raw++;
    if (!f->mode)
        return;
    f->acc = f->acc << 8 | b;
    if (++f->nacc == 3) {
        fe_c(f, f->acc >> 18);
        fe_c(f, f->acc >> 12);
        fe_c(f, f->acc >> 6);
        fe_c(f, f->acc);
        f->acc = 0;
        f->nacc = 0;
    }
}

static void fe_v(struct fe *f, uint32_t v)
{
    while (v >= 0x80u) {
        fe_b(f, v | 0x80u);
        v >>= 7;
    }
    fe_b(f, v);
}

struct ftake {
    struct lr_pool *p;
    struct lr_arena *a;
    unsigned buf, n, mbind, mfrac;
    uint32_t T;                       /* (mfrac's bit 16: a knob take, its events any int; else floats, no Inf / NaN) */
};

/* B of a free take through f (every byte, then the base64 tail); 0 if it breaks a rule of the format. Streamed (mode
   2) it returns 1 with f->stage below 2 when xbuf is nearly full: the caller writes it out and calls again (the file
   writes come from the caller's frame, not from down here) */
static int fe_take(const struct ftake *t, struct fe *f)
{
    if (!f->stage) {
        fe_b(f, t->mfrac >> 16 ? LR_VERSION_KNOB : LR_VERSION_FREE);
        fe_b(f, t->mbind);
        fe_v(f, t->mfrac & 0xffffu);
        fe_v(f, t->T);
        fe_v(f, t->n);
        f->stage = 1;
        f->i = f->pp = f->pb = 0;
    }
    for (; f->i < t->n; f->i++) {
        if (f->mode == 2 && f->o + FE_ROOM > f->end)
            return !f->bad;
        unsigned i = f->i;
        const volatile u32_alias *w = (const volatile u32_alias *)lr_ev_at(t->p, t->a, t->buf, i);
        uint32_t pos = w[0], bits = w[1];
        if (pos < f->pp || pos >= t->T || (!i && pos) || (!(t->mfrac >> 16) && (bits & LR_EXP) == LR_EXP))
            return 0;
        fe_v(f, pos - f->pp);
        fe_v(f, lr_zz((int32_t)(bits - f->pb)));
        f->pp = pos;
        f->pb = bits;
        if (f->bad)
            return 0;
    }
    f->stage = 2;
    uint32_t s = f->sum;
    fe_b(f, s);
    fe_b(f, s >> 8);
    if (f->nacc == 1) {
        fe_c(f, f->acc >> 2);
        fe_c(f, f->acc << 4);
    } else if (f->nacc == 2) {
        fe_c(f, f->acc >> 10);
        fe_c(f, f->acc >> 4);
        fe_c(f, f->acc << 2);
    }
    return !f->bad;
}

static const char src_open[] = " src=\"lv";
static const char src_close[] = "\"";

static const char *free_name(struct lr_pool *p, volatile struct lr_lane *l)
{
    struct ftake t;
    struct fe f;
    t.p = p;
    t.a = lr_arena_of(p);
    for (unsigned k = 0;; k++) {
        uint32_t s = l->serial;
        barrier();
        t.buf = l->buf;
        t.n = l->count;
        t.T = l->len;
        t.mbind = l->mbind;
        t.mfrac = l->mfrac | (l->loops == LR_LOOPS_KNOB ? 0x10000u : 0u);
        if (l->take != LR_TAKE || !t.n || t.n > LR_TAKE_MAX || t.buf >= LR_BUFS || !t.T || t.T > LR_LEN_MAX ||
            (t.n > LR_CAP && !t.a) || (t.mbind > LR_BAR && t.mbind != 0xffu))
            return lv_none;
        lr_pin(t.a, 0, t.buf);        /* its events and chunks stay as they are while they are read */
        barrier();
        if (l->serial == s)
            break;
        lr_unpin(t.a, 0);
        if (k)
            return lv_none;
    }
    const char *r = lv_none;
    void *fil;
    f.o = f.beg = f.end = 0;
    f.acc = f.nacc = f.raw = f.sum = 0;
    f.run = LR_SEP_EVERY;
    f.mode = f.stage = 0;
    f.bad = 0;
    if (fe_take(&t, &f)) {
        uint32_t chars = (f.raw * 4u + 2u) / 3u, total = 2u + chars + (chars - 1u) / LR_SEP_EVERY + 1u;
        f.beg = f.o = p->xbuf;
        f.acc = f.nacc = f.raw = f.sum = 0;
        f.run = LR_SEP_EVERY;
        f.stage = 0;
        if (total <= LR_XBUF) {       /* the name: as a 0x10 take's */
            f.end = p->xbuf + LR_XBUF - 1u;
            f.mode = 1;
            *f.o++ = 'l';
            *f.o++ = 'v';
            if (fe_take(&t, &f)) {
                *f.o = 0;
                r = p->xbuf;
            }
        } else if ((fil = FIL_PTR) != 0) {   /* streamed: the attribute written here, no name returned */
            unsigned w = 0;
            /* through stock's disk buffer: FatFs hands whole sectors to the SD's DMA where they lie, and that one is
               uncached and at a word's address (xbuf is neither: under a sector a write, FatFs copies it) */
            char *b = DISK_BUF ? DISK_BUF : p->xbuf;
            unsigned room = DISK_BUF ? DISK_BUF_SIZE & ~511u : 511u;
            f.mode = 2;
            fw_f_write(fil, src_open, sizeof src_open - 1u, &w);
            for (int more = 1; more;) {   /* (checked by the first pass: it cannot break a rule now) */
                f.o = f.beg = b + (DISK_BUF ? FIL_POS(fil) & 511u : 0u);
                f.end = b + room;
                more = fe_take(&t, &f) && f.stage < 2;
                if (f.o > f.beg)
                    fw_f_write(fil, f.beg, (unsigned)(f.o - f.beg), &w);
            }
            fw_f_write(fil, src_close, sizeof src_close - 1u, &w);
            r = 0;
        }
    }
    lr_unpin(t.a, 0);
    return r;
}

const char *lr_xml_name(uint32_t code)
{
    if (LR_IS_KEPT(code))
        return kept_name(code);
    volatile struct lr_lane *l = lr_lane_of(code);
    struct lr_pool *p = lr_pool(0);
    if (!l || !p)
        return lv_none;
    if (LR_IS_FREE(l->loops))
        return free_name(p, l);
    for (unsigned k = 0;; k++) {
        uint32_t s = l->serial;
        barrier();
        const char *r = encode(p, l);
        barrier();
        if (l->serial == s || k)
            return r ? r : lv_none;
    }
}

/* ---- the decoder ---- */
static uint32_t b64_val(uint32_t c)
{
    if (c - 'A' < 26u)
        return c - 'A';
    if (c - 'a' < 26u)
        return c - 'a' + 26u;
    if (c - '0' < 10u)
        return c - '0' + 52u;
    if (c == '-')
        return 62;
    if (c == '_')
        return 63;
    return 64;
}

struct rd {
    const uint8_t *p, *end;
    int bad;
};

static uint32_t rd_v(struct rd *r)
{
    uint32_t v = 0;
    for (unsigned k = 0; k < 5; k++) {
        if (r->p >= r->end) {
            r->bad = 1;
            return 0;
        }
        uint32_t b = *r->p++;
        if (k == 4 && b > 0x0fu) {      /* a fifth byte holds the top 4 bits only */
            r->bad = 1;
            return 0;
        }
        v |= (b & 0x7fu) << (7 * k);
        if (!(b & 0x80u))
            return v;
    }
    r->bad = 1;
    return 0;
}

/* name (after "lv") into lane l: its take, or nothing if anything is wrong */
static void decode(struct lr_pool *p, volatile struct lr_lane *l, const char *s)
{
    uint8_t *raw = (uint8_t *)p->xbuf;
    uint32_t n = 0, acc = 0, nb = 0;
    for (;; s++) {
        uint32_t c = (uint8_t)*s;
        if (!c)
            break;
        if (c == '\'')
            continue;
        uint32_t v = b64_val(c);
        if (v > 63u)
            return;
        acc = acc << 6 | v;
        nb += 6;
        if (nb >= 8) {
            nb -= 8;
            if (n >= LR_RAW_MAX)
                return;
            raw[n++] = (uint8_t)(acc >> nb);
            acc &= (1u << nb) - 1u;
        }
    }
    if (nb >= 6 || acc || n < 9)        /* a lone last character, bits left over, or shorter than one event */
        return;
    uint32_t sum = 0;
    for (uint32_t i = 0; i < n - 2; i++)
        sum += raw[i];
    if ((raw[n - 2] | (uint32_t)raw[n - 1] << 8) != (sum & 0xffffu))
        return;
    uint32_t loops = raw[0] & 0x0fu, bind = raw[1], buf = l->buf;
    if ((raw[0] & 0xf0u) != LR_VERSION || loops - 1u > 1u || bind > LR_BAR || buf >= LR_BUFS)
        return;
    struct rd r = {raw + 2, raw + n - 2, 0};
    uint32_t len = rd_v(&r), start = rd_v(&r), cnt = rd_v(&r);
    if (r.bad || !len || len > LR_LEN_MAX || start >= loops * len || !cnt || cnt > LR_CAP)
        return;
    volatile u32_alias *w = (volatile u32_alias *)lr_buf(p, buf);
    uint32_t total = loops * len, pp = 0, pb = 0;
    for (uint32_t i = 0; i < cnt; i++, w += 2) {
        uint32_t d = rd_v(&r), z = rd_v(&r);
        if (r.bad || d >= total - pp || (!i && d))
            return;
        pp += d;
        pb += (uint32_t)lr_unzz(z);
        if ((pb & LR_EXP) == LR_EXP)
            return;
        w[0] = pp;
        w[1] = pb;
    }
    if (r.p != r.end)
        return;
    l->loops = (uint8_t)loops;
    l->bind = (uint8_t)bind;
    l->len = len;
    l->start = start;
    l->count = (uint16_t)cnt;
    barrier();
    l->take = LR_TAKE;
    l->serial = l->serial + 1u;
}

/* ---- a free take (2.7): read in two passes over the characters, no buffer of B ---- */
struct br {
    const char *s;
    uint32_t acc;
    unsigned nb;
    int bad;
};

static int br_byte(struct br *r)      /* the next byte of B, -1 at the end (or a bad character: bad) */
{
    while (r->nb < 8u) {
        uint32_t c = (uint8_t)*r->s;
        if (!c)
            return -1;
        r->s++;
        if (c == '\'')
            continue;
        uint32_t v = b64_val(c);
        if (v > 63u) {
            r->bad = 1;
            return -1;
        }
        r->acc = r->acc << 6 | v;
        r->nb += 6;
    }
    r->nb -= 8;
    int b = (int)(r->acc >> r->nb) & 0xff;
    r->acc &= (1u << r->nb) - 1u;
    return b;
}

static uint32_t br_v(struct br *r, uint32_t *left)   /* a varint within the `left` bytes before the sum */
{
    uint32_t v = 0;
    for (unsigned k = 0; k < 5; k++) {
        int b = *left ? br_byte(r) : -1;
        if (b < 0 || (k == 4 && b > 0x0f)) {
            r->bad = 1;
            return 0;
        }
        --*left;
        v |= ((uint32_t)b & 0x7fu) << (7 * k);
        if (!(b & 0x80))
            return v;
    }
    r->bad = 1;
    return 0;
}

static void decode_free(struct lr_pool *p, volatile struct lr_lane *l, const char *s)
{
    struct br r = {s, 0, 0, 0};
    uint32_t n = 0, sum = 0, w0 = 0, w1 = 0;
    for (int b; (b = br_byte(&r)) >= 0; n++) {   /* pass 1: the length and the sum */
        if (n >= 2)
            sum += w0;
        w0 = w1;
        w1 = (uint32_t)b;
    }
    if (r.bad || r.nb >= 6 || r.acc || n < 9 || (w0 | w1 << 8) != (sum & 0xffffu))
        return;
    uint32_t left = n - 2u, buf = l->buf;
    r.s = s;
    r.acc = r.nb = 0;
    int v0 = br_byte(&r), mb = br_byte(&r);
    left -= 2u;
    uint32_t mfrac = br_v(&r, &left), T = br_v(&r, &left), cnt = br_v(&r, &left);
    uint32_t exp = v0 == (int)LR_VERSION_KNOB ? 0u : LR_EXP;
    if ((v0 & ~1) != (int)LR_VERSION_FREE || (mb > (int)LR_BAR && mb != 0xff) || r.bad || mfrac > 0xffffu || !T ||
        T > LR_LEN_MAX || !cnt || cnt > LR_TAKE_MAX || buf >= LR_BUFS)
        return;
    struct lr_arena *a = cnt > LR_CAP ? lr_arena(1) : 0;
    if (cnt > LR_CAP && !a)
        return;                       /* no room for the arena: the lane stays empty */
    uint32_t pp = 0, pb = 0, taken = 0, i = 0;
    for (; i < cnt; i++) {
        uint32_t d = br_v(&r, &left), z = br_v(&r, &left);
        if (r.bad || d >= T - pp || (!i && d))
            break;
        pp += d;
        pb += (uint32_t)lr_unzz(z);
        if (exp && (pb & LR_EXP) == LR_EXP)
            break;
        if (i >= LR_CAP && !((i - LR_CAP) & (LR_CHUNK - 1u))) {
            int c = lr_chunk_take(a);
            if (c < 0)
                break;
            a->list[buf][taken++] = (uint8_t)c;
        }
        volatile u32_alias *w = (volatile u32_alias *)lr_ev_at(p, a, buf, i);
        w[0] = pp;
        w[1] = pb;
    }
    if (i < cnt || left) {
        lr_chunks_free(a, buf, LR_CAP + taken * LR_CHUNK);
        return;
    }
    l->loops = (uint8_t)(exp ? LR_LOOPS_FREE : LR_LOOPS_KNOB);
    l->bind = (uint8_t)LR_SECS;
    l->len = T;
    l->start = LR_START_NOW;          /* it starts where it is first played */
    l->mbind = (uint8_t)mb;
    l->mfrac = (uint16_t)mfrac;
    l->count = (uint16_t)cnt;
    barrier();
    l->take = LR_TAKE;
    l->serial = l->serial + 1u;
}

/* the first byte of B (its version), -1 if there is none */
static int first_byte(const char *s)
{
    struct br r = {s, 0, 0, 0};
    return br_byte(&r);
}

/* ---- a project that Pack reads ----
   In the heap, which is the command's while it runs. There is always room: the text of the file, or of the piece of it
   that is read (bigproj.c), has just left a hole there, and is longer than all the takes in it (scr_memory_take fills
   holes first). The takes of the pieces before stay: bigproj.c looks at what is left before it reads the next one, and
   if that is not enough Pack ends there, says so and has written nothing */
struct kept {
    struct kept *next;                /* the one before it in the file */
    uint32_t number;                  /* in the file, from 0: its code */
    char text[];                      /* what follows "lv" */
};
#define KEPT_MOST (LR_KEPT_LANES * 128u)  /* (a project has 12 slots in each of about 100 cells) */
#define SECTOR 512u

/* The last one kept, 0: none */
static struct kept **kept_last(struct lr_state *st)
{
    return (struct kept **)(void *)st->xml;
}

/* How long a take's text is, its 0 too; 0: it is no take, some letter is not one of ours */
static uint32_t take_bytes(const char *text)
{
    uint32_t bytes = 0;
    for (; text[bytes]; bytes++)
        if (b64_val((uint8_t)text[bytes]) > 63u && text[bytes] != '\'')
            return 0;
    return bytes + 1u;
}

/* -> the code that kept_name finds it by */
static uint32_t keep_take(const char *text)
{
    struct lr_state *st = lr_state();
    const uint32_t bytes = take_bytes(text);
    if (!st || !bytes)
        return LR_CODE_NOLANE;
    struct kept **last = kept_last(st);
    const uint32_t number = *last ? (*last)->number + 1u : 0u;
    struct kept *kept = number < KEPT_MOST ? scr_memory_take(sizeof *kept + bytes) : 0;
    if (!kept)
        return LR_CODE_NOLANE;
    kept->next = *last;
    kept->number = number;
    fw_memcpy(kept->text, text, bytes);
    *last = kept;
    return LR_CODE(LR_LANES + number % LR_KEPT_LANES, number / LR_KEPT_LANES);
}

/* One letter as the printer writes it -> where the next one goes */
static char *put_letter(char *to, char letter)
{
    if (letter != '\'') {
        *to++ = letter;
        return to;
    }
    for (const char *from = "&apos;"; *from; from++)
        *to++ = *from;
    return to;
}

/* The whole attribute straight into the file, as free_name writes a long one */
static void write_kept(const char *text)
{
    void *fil = FIL_PTR;
    const char *const end = DISK_BUF + (DISK_BUF_SIZE & ~(SECTOR - 1u)) - sizeof "&apos;";
    unsigned written = 0;
    fw_f_write(fil, src_open, sizeof src_open - 1u, &written);
    while (*text) {
        char *const begin = DISK_BUF + (FIL_POS(fil) & (SECTOR - 1u)), *to = begin;
        while (*text && to < end)
            to = put_letter(to, *text++);
        fw_f_write(fil, begin, (unsigned)(to - begin), &written);
    }
    fw_f_write(fil, src_close, sizeof src_close - 1u, &written);
}

/* lr_xml_name for a take that is kept. 0: its attribute is written */
static const char *kept_name(uint32_t code)
{
    const uint32_t number = LR_GEN(code) * LR_KEPT_LANES + LR_LANE(code) - LR_LANES;
    struct lr_state *st = lr_state();
    const struct kept *kept = st ? *kept_last(st) : 0;
    while (kept && kept->number != number)
        kept = kept->next;
    if (!kept)
        return lv_none;
    write_kept(kept->text);
    return 0;
}

/* Pack's command has ended by the next pass, its copies of the scripts (scr_packs) later. The heap: as for a command */
void lr_xml_pass(struct lr_state *st)
{
    struct kept **last = kept_last(st);
    uint8_t *j3 = (uint8_t *)st - J3_LREC;
    if (!*last || scr_packs(j3) || !wt_heap_in(j3 + J3_WT))
        return;
    while (*last) {
        struct kept *kept = *last;
        *last = kept->next;
        scr_memory_give(kept);
    }
    wt_fileop_idle(j3 + J3_WT);
}

/* ---- a slot's name in a file that is read -> its code */
uint32_t lr_xml_code(const char *name)
{
    const int waits = name[2] == '.' && !name[3];   /* for its REC press */
    const unsigned command = sl_running();
    if (command == COMMAND_CLEAN)
        return LR_CODE_NOLANE;        /* it wants to know the samples alone */
    if (command == COMMAND_PACK)
        return waits ? LR_CODE_PEND : keep_take(name + 2);
    if (waits) {                      /* reserved after the load (lr_frame) */
        lr_pool(1);
        return LR_CODE_PEND;
    }
    int k = lr_lane_load();
    struct lr_pool *p = lr_pool(0);
    if (k < 0 || k >= (int)LR_LANES || !p)
        return LR_CODE_NOLANE;
    volatile struct lr_lane *l = &p->lane[k];
    if ((first_byte(name + 2) & ~1) == (int)LR_VERSION_FREE)   /* 0x20 / 0x21 */
        decode_free(p, l, name + 2);
    else
        decode(p, l, name + 2);
    return LR_CODE(k, l->gen);
}
