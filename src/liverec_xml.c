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
 */
#include <stdint.h>
#include "liverec.h"

#define LR_VERSION 0x10u
#define LR_LEN_MAX (1u << 30)
#define LR_EXP 0x7f800000u      /* a float's exponent bits: all set = Inf or NaN */

typedef uint32_t u32_alias __attribute__((may_alias));
#define barrier() __asm__ volatile("" ::: "memory")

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

const char *lr_xml_name(uint32_t code)
{
    volatile struct lr_lane *l = lr_lane_of(code);
    struct lr_pool *p = lr_pool(0);
    if (!l || !p)
        return lv_none;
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

uint32_t lr_xml_code(const char *name)
{
    int k = lr_lane_load();
    struct lr_pool *p = lr_pool(0);
    if (k < 0 || k >= (int)LR_LANES || !p)
        return LR_CODE_NOLANE;
    volatile struct lr_lane *l = &p->lane[k];
    decode(p, l, name + 2);
    return LR_CODE(k, l->gen);
}
