/*
 * Tools > Main "Clips Order:" Bottom to top / Top to bottom (2.8): where the numbers sit on the 4 x 4 grids (gridorder.c).
 * A global setting, saved in settings.tml as "clipsorder" with the other Tools settings: 0 = Bottom to top, stock's (1 at
 * the bottom left, 16 at the top right), any other value = Top to bottom (1 at the top left, 16 at the bottom right).
 * Its store entry comes from the global defaults (master.c, bank 1: Top to bottom); its registration, its Tools row and
 * all that applies it exist only with bank 2 (chopmode_b2.c, monitor.c mon_rows). Without bank 2 the entry is
 * unregistered: the grids are stock's, nothing reads it and stock's settings writer skips it.
 */
#ifndef GRIDORDER_H
#define GRIDORDER_H
#include <stdint.h>
#define P_GORD 0x196        /* free in stock and in ours (test_gridboot.py: the booted registry) */
#define GORD_DEFAULT 1      /* Top to bottom */
#define GORD_IDX 44u        /* its place in the global store as the defaults build it: right after Monitoring's (MON_IDX) */

void gord_register(void *table);    /* the app's registration, with bank 2 there (chopmode_b2.c) */
void gord_row(void *list);          /* Tools Main's row, after Monitoring (monitor.c mon_rows) */
void gord_change(void);             /* the order asked for is not the one the screens have, or that is not known here */

/* Once a GUI frame, before the frame is drawn (wavetable_b2.c wt_poll_b2). 12 instructions while nothing changes: the
   entry at its place in the store against the mark of the order the screens have, stock's own second entry of the Pads
   knobs' walk (0x31 in stock's order, 0x01 turned: gridorder.c), so no state of ours: 0 with 0x31 or 1 with 0x01 is
   settled. Anything else (a store the defaults did not build, another value) is gord_change's to tell. A store with no
   entries yet: nothing to look at. */
static inline __attribute__((always_inline)) void gord_frame(void)
{
    const uint8_t *e = *(const uint8_t *const *)(0x24020088u + 0x8c90u + 4u);
    if (e && (*(const uint16_t *)(e + 8u * GORD_IDX) != P_GORD ||
        *(const uint32_t *)(e + 8u * GORD_IDX + 4u) + (*(const uint16_t *)(0x2402ef74u + 8u + 4u) >> 5) != 1u))
        gord_change();
}
#endif
