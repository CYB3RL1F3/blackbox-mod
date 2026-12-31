/*
 * Small rectangle fills on the CPU. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, leaf code (it calls
 * only stock, at a fixed address). Display only: no audio code is touched.
 *
 * Stock: every filled rectangle of the 320 x 240 L8 frame surface (FUN_0808f920, orientation 1: bl @0x0808f95e) goes
 * to FUN_08041c68(dma2d object, colour * 0x01010101, rect, surface), which for an L8 surface (format 5) splits each
 * row into a head (bytes up to the next word of x), whole words and a tail: it programs the DMA2D (HAL Init, both
 * layers, ~330 instructions), lets it fill the words (register to memory, ARGB8888, the colour word, output offset
 * width / 4 - words) and writes the head and tail bytes itself, then polls until the transfer is done; with no whole
 * word (a rect under 4 to 7 px wide) it still programs the DMA2D, then writes every byte itself. Rows run up from
 * row0 = height - y - h (y up), x from rect + 8, y from rect + 0xa, w / h at rect + 4 / + 6. The Sequence Grid's
 * full redraw is ~2,300 such rectangles, the piano roll's frame ~50.
 *
 * This (rename_thunk.S's dispatcher, bank 2 live), for a rect on an L8 surface whose rows are whole words (width a
 * multiple of 4, buffer word aligned, 1 byte a pixel) and inside it: the same bytes in the same rows and columns.
 * A small one (DF_COST) is written here whole, the DMA2D not used. A larger one is stock's own fill, called unchanged
 * (its HAL Init, both ConfigLayer calls, Start, the head / tail bytes and Poll), so the DMA2D is programmed exactly as
 * stock programs it for every rect the CPU does not take.
 * Cost (emulated, the DMA2D waits left out on both sides): every small rect fewer instructions than stock's, a larger
 * one stock's plus the checks here and the dispatcher (test_dfill.py), a 0-size one ~10 more (the dispatcher); on the
 * unit each small rect also loses its DMA2D start and wait.
 */
#include <stdint.h>

#define FN(addr) ((addr) | 1u)
typedef void (*fill_fn)(void *obj, uint32_t colour, const uint16_t *rect, const uint8_t *surf);
#define fw_fill  ((fill_fn)FN(0x08041c68))

/* The CPU takes a rect with no whole word in a row (stock writes those bytes itself too, after its set-up), or one whose
   rows x (16 + 6 x words) instructions stay under stock's ~300 of set-up (test_dfill.py: every shape fewer). */
#define DF_COST 256u

/* n bytes of c at the start of each row from row up to end (one row W bytes on). Only for a rect with no whole word in
   a row, so 1 <= n <= 6 (a head of at most 3 and a tail under 4): straight stores, no byte loop, so a tall narrow rect
   never costs more than stock's own byte loop (test_dfill.py: every no-word shape up to 240 rows). */
static void edges(uint8_t *row, uint8_t *end, unsigned W, unsigned n, uint8_t c)
{
    for (; row != end; row += W) {
        volatile uint8_t *p = row;                 /* volatile: never a memset call (bank 2 has none) */
        switch (n) {
        case 6:
            p[5] = c;
            __attribute__((fallthrough));
        case 5:
            p[4] = c;
            __attribute__((fallthrough));
        case 4:
            p[3] = c;
            __attribute__((fallthrough));
        case 3:
            p[2] = c;
            __attribute__((fallthrough));
        case 2:
            p[1] = c;
            __attribute__((fallthrough));
        default:
            p[0] = c;
        }
    }
}

void dfill_b2(uint8_t *obj, uint32_t colour, const uint16_t *rect, const uint8_t *surf)
{
    unsigned w = rect[2], h = rect[3], x = rect[4], y = rect[5];
    if (!w || !h)
        return;                                   /* stock's first test: nothing drawn, nothing set */
    uint8_t *buf = *(uint8_t *const *)surf;
    unsigned W = *(const uint16_t *)(surf + 4), H = *(const uint16_t *)(surf + 6);
    if (surf[8] != 5 || *(const uint16_t *)(surf + 0xa) != 1 || (W & 3u) || ((uintptr_t)buf & 3u) || x + w > W ||
        y + h > H) {
        fw_fill(obj, colour, rect, surf);
        return;
    }
    unsigned head = (4u - (x & 3u)) & 3u;
    if (head > w)
        head = w;
    unsigned words = (w - head) >> 2, tail = (w - head) & 3u;
    if (words && h * (16u + 6u * words) > DF_COST) {   /* a larger one: stock's own fill, unchanged */
        fw_fill(obj, colour, rect, surf);
        return;
    }
    uint8_t c = (uint8_t)colour;
    uint32_t cw = c * 0x01010101u;
    uint8_t *row = buf + (H - y - h) * W + x, *end = row + h * W;
    if (!words) {                                 /* no whole word in a row: bytes */
        edges(row, end, W, w, c);
        return;
    }
    for (; row != end; row += W) {
        volatile uint8_t *p = row;
        unsigned i;
        for (i = head; i; i--)
            *p++ = c;
        volatile uint32_t *q = (volatile uint32_t *)p;
        for (i = words; i; i--)
            *q++ = cw;
        p = (volatile uint8_t *)q;
        for (i = tail; i; i--)
            *p++ = c;
    }
}
