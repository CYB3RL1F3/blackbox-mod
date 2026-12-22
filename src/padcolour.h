/* Pad and sequence colours: the setting and the hooks (padcolour.c, bank 1), the drawing (padcol_draw.c, bank 2). */
#ifndef PADCOLOUR_H
#define PADCOLOUR_H
#include <stdint.h>

int padcol_clut(uint8_t *gui);                  /* theme.c, before each frame: the shades into the DMA2D CLUT */

/* bank 2 (padcol_draw.c): call only with b2_live() */
unsigned padcol_of(const void *store);          /* a pad's or sequence's colour 1..20, 0 = Auto (out of range too) */
int store_last(const void *store, unsigned id);   /* stock's get FUN_08093e9c, searched from the end */
int padcol_index(unsigned colour, int playing); /* palette index of colour 1..20 in a shade; 0 = Auto */
int padcol_label(unsigned colour, int playing); /* palette index of the label that reads on that fill */
void padcol_fill_b2(const int32_t *rect, int colour, void *canvas);
void padcol_status_b2(uint8_t *cell, int32_t status);
int padcol_dot_b2(const uint8_t *ov, const uint8_t *dot, const int32_t *slot);   /* an overlay's dot colour, 0 = stock's */
int padcol_clut_b2(uint8_t *gui);

#endif
