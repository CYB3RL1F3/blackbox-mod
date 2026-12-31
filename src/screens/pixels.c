/*
 * Stock's rectangle outline, line and doubled-glyph draws, without a call per pixel (bank 2). Original 1010music Blackbox,
 * firmware 3.1.9. GUI task only.
 *
 * FUN_0808e994 (outline: rect {x, y, w, h}, colour, surface), FUN_0808ea7e (line: &p0, &p1, colour, surface) and
 * FUN_0808ed4c (one glyph drawn at twice its size: x, y, font, char, [sp] colour, [sp + 4] surface) call stock's
 * set-pixel FUN_0808f524 once for every pixel: some 20 instructions a pixel spent on the call, its format and
 * orientation tests and its address. Every screen of the unit draws on one surface, 8-bit (format 5) in orientation 1
 * (y counts upward: row h - 1 - y), and for that surface set-pixel is exactly
 *
 *     if (y < h) buf[(h - 1 - y) * w + x] = colour;          (x is NOT checked: stock's own arithmetic, no clip)
 *
 * so these write the same bytes themselves - whole rows of a rectangle at once, a line's pixels with the address
 * stepped, a glyph's set bits only. Each keeps stock's own coordinates (its 16-bit truncations, its fixed-point line
 * steps, its glyph bit order) and so writes exactly the bytes stock writes, the same pixels in the same colour; any
 * other surface, and any shape whose pixels would leave the surface's rows sideways (stock then writes into the row
 * beside it), goes to stock's own function instead. The calls reach these through pixels_thunk.S (rename_thunk.S's
 * shared dispatcher, patches/pixels.py), so without bank 2 every call is stock's.
 */
#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")

#include <stdint.h>

struct px_surf {
    uint8_t *buf;
    uint16_t w, h;
    uint8_t fmt, orient;
};

struct px_font {
    const uint8_t *bits;
    uint16_t w, h;
};

typedef uint32_t __attribute__((may_alias, aligned(4))) px_word;
typedef uint16_t __attribute__((may_alias, aligned(1))) px_half;   /* two pixels, at any address: the store the compiler
                                                                      made of the byte pairs below since they exist */

#define FW_RECT 0x0808E995u   /* FUN_0808e994 (Thumb) */
#define FW_LINE 0x0808EA7Fu   /* FUN_0808ea7e */
#define FW_TEXT 0x0808ED4Du   /* FUN_0808ed4c */

static inline int px_mine(const struct px_surf *s)
{
    return s->fmt == 5 && s->orient == 1;
}

/* Row y's first byte (y < h). */
static inline uint8_t *px_row(const struct px_surf *s, uint32_t y)
{
    return s->buf + (s->h - 1u - y) * s->w;
}

/* n bytes of c from p: words for the middle of a long row. */
static void px_span(uint8_t *p, uint32_t n, uint32_t c)
{
    c &= 0xFFu;
    if (n >= 8) {
        while ((uintptr_t)p & 3u) {
            *p++ = (uint8_t)c;
            n--;
        }
        uint32_t c4 = c * 0x01010101u;
        for (; n >= 4; n -= 4, p += 4)
            *(px_word *)p = c4;
    }
    while (n--)
        *p++ = (uint8_t)c;
}

void px_rect_b2(const int32_t *r, uint32_t c, struct px_surf *s)
{
    int32_t x = r[0], y = r[1], w = r[2], h = r[3];
    uint32_t sw = s->w, sh = s->h;
    if (!px_mine(s) || w < 1 || x < 0 || (uint32_t)x > sw || (uint32_t)w > sw - (uint32_t)x) {
        ((void (*)(const int32_t *, uint32_t, struct px_surf *))FW_RECT)(r, c, s);
        return;
    }
    /* stock: for each i < w the top (y) and the bottom (y + h - 1) pixel, then for each j < h the left and right */
    uint32_t top = (uint16_t)y, bot = (uint16_t)((uint32_t)y + (uint32_t)h - 1u);
    if (top < sh)
        px_span(px_row(s, top) + x, (uint32_t)w, c);
    if (bot < sh && bot != top)
        px_span(px_row(s, bot) + x, (uint32_t)w, c);
    for (int32_t j = 0; j < h; j++) {
        uint32_t yy = (uint16_t)((uint32_t)y + (uint32_t)j);
        if (yy < sh) {
            uint8_t *p = px_row(s, yy) + x;
            p[0] = (uint8_t)c;
            p[w - 1] = (uint8_t)c;
        }
    }
}

void px_line_b2(const int32_t *p0, const int32_t *p1, uint32_t c, struct px_surf *s)
{
    int32_t x0 = p0[0], y0 = p0[1], x1 = p1[0], y1 = p1[1];
    uint32_t sw = s->w, sh = s->h;
    if (!px_mine(s))
        goto stock;
    if (x0 == x1) {                                  /* stock: every y from the lower to the higher, both ends */
        int32_t lo = y0 > y1 ? y1 : y0, hi = y0 > y1 ? y0 : y1;
        uint32_t x = (uint16_t)x0;
        if (x >= sw || lo < 0 || hi > 0xFFFF)
            goto stock;
        if ((uint32_t)hi >= sh)
            hi = (int32_t)sh - 1;                    /* the rows set-pixel skips */
        if (lo > hi)
            return;
        uint8_t *p = px_row(s, (uint32_t)lo) + x;
        for (int32_t n = hi - lo; n >= 0; n--, p -= sw)
            *p = (uint8_t)c;
        return;
    }
    if (y0 == y1) {                                  /* every x from the lower to the higher at y0 */
        int32_t lo = x0 > x1 ? x1 : x0, hi = x0 > x1 ? x0 : x1;
        uint32_t y = (uint16_t)y0;
        if (y >= sh)
            return;                                  /* set-pixel skips every one */
        if (lo < 0 || (uint32_t)hi >= sw)
            goto stock;
        px_span(px_row(s, y) + lo, (uint32_t)(hi - lo) + 1u, c);
        return;
    }
    {
        /* stock's fixed-point walk: n = the longer side, steps (d << 16) / n, n + 1 points, each coordinate
           its 16.16 value truncated toward zero, then its low 16 bits */
        if ((uint32_t)(x0 + 0x4000) > 0x7FFFu || (uint32_t)(x1 + 0x4000) > 0x7FFFu ||
            (uint32_t)(y0 + 0x4000) > 0x7FFFu || (uint32_t)(y1 + 0x4000) > 0x7FFFu)
            goto stock;                              /* (so no 16.16 value below can overflow) */
        int32_t dx = x1 - x0, dy = y1 - y0;
        int32_t ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy;
        int32_t n = ay < ax ? ax : ay;
        int32_t sx = (dx * 65536) / n, sy = (dy * 65536) / n;
        int32_t fx = x0 * 65536, fy = y0 * 65536;
        uint8_t *buf = s->buf;
        for (int32_t i = 0; i <= n; i++, fx += sx, fy += sy) {
            uint32_t yy = (uint32_t)(fy < 0 ? fy + 0xFFFF : fy) >> 16;
            if (yy < sh) {
                uint32_t xx = (uint32_t)(fx < 0 ? fx + 0xFFFF : fx) >> 16;
                buf[(sh - 1u - yy) * sw + xx] = (uint8_t)c;    /* set-pixel's own address: no x check */
            }
        }
        return;
    }
stock:
    ((void (*)(const int32_t *, const int32_t *, uint32_t, struct px_surf *))FW_LINE)(p0, p1, c, s);
}

void px_text_b2(int32_t x, int32_t y, const struct px_font *f, uint32_t ch, uint32_t c, struct px_surf *s)
{
    uint32_t g = ch - 0x20u, fh = f->h, fw = f->w;
    if (g > 0x5Fu || fh == 0)
        return;                                      /* stock draws nothing */
    if (!px_mine(s) || fw == 0 || fw > 24 || x < 0 || (uint32_t)x + 2u * fw > s->w) {
        ((void (*)(int32_t, int32_t, const struct px_font *, uint32_t, uint32_t, struct px_surf *))FW_TEXT)
            (x, y, f, ch, c, s);
        return;
    }
    uint32_t bpr = (fw + 7u) >> 3, pad = bpr * 8u - fw, sh = s->h;
    const uint8_t *row = f->bits + fh * (g * bpr);
    uint32_t r = (uint16_t)((uint32_t)y - 2u + 2u * fh);       /* the glyph's first row's lower line; upper: r + 1 */
    uint8_t *base = s->buf + x;
    c &= 0xFFu;
    if (r + 1u < sh && r + 2u >= 2u * fh) {          /* every line on the surface, as on every screen (2.8): a row's two
                                                        lines from one address, its set bits from the left */
        uint32_t w = s->w, step = 2u * w, c2 = c | c << 8;
        uint8_t *hi = base + (sh - 2u - r) * w;
        for (; fh; fh--, row += bpr, hi += step) {
            uint32_t bits = (uint32_t)row[0] << 24;
            if (bpr > 1u) {
                bits |= (uint32_t)row[1] << 16;
                if (bpr > 2u)
                    bits |= (uint32_t)row[2] << 8;
            }
            bits = bits >> (32u - fw) << (32u - fw);   /* bit 31 is the left column; none past the glyph's width */
            if (!bits)
                continue;
            uint8_t *lo = hi + w;
            do {
                uint32_t n = (uint32_t)__builtin_clz(bits);
                bits &= ~(0x80000000u >> n);
                ((px_half *)hi)[n] = (uint16_t)c2;
                ((px_half *)lo)[n] = (uint16_t)c2;
            } while (bits);
        }
        return;
    }
    for (uint32_t k = 0; k < fh; k++, row += bpr, r = (uint16_t)(r - 2u)) {
        uint32_t bits = bpr == 1 ? row[0] : bpr == 2 ? (uint32_t)row[0] << 8 | row[1]
                                                     : (uint32_t)row[0] << 16 | (uint32_t)row[1] << 8 | row[2];
        bits >>= pad;                                /* bit fw - 1 is the left column, bit 0 the right */
        if (!bits)
            continue;
        uint32_t up = (uint16_t)(r + 1u);
        uint8_t *lo = r < sh ? base + (sh - 1u - r) * s->w : 0;
        uint8_t *hi = up < sh ? base + (sh - 1u - up) * s->w : 0;
        while (bits) {
            uint32_t b = 31u - (uint32_t)__builtin_clz(bits);
            uint32_t at = 2u * (fw - 1u - b);
            bits &= ~(1u << b);
            if (hi) {
                hi[at] = (uint8_t)c;
                hi[at + 1] = (uint8_t)c;
            }
            if (lo) {
                lo[at] = (uint8_t)c;
                lo[at + 1] = (uint8_t)c;
            }
        }
    }
}
