/*
 * Tools > MIDI "PGM Out:" Off, 1 .. 128 and "PGM Ch:" 1 .. 16 (2.12): the MIDI Program Change a project sends, so that it
 * recalls its sound on the synth beside the unit (pgm.c). Saved with the project, in its EQ record (preset.xml: pgmout,
 * pgmch), and only once one of the two rows was turned: a project without them reads Off and channel 1. Bank 2 only: without
 * it there are no rows, nothing is registered, read or sent.
 */
#ifndef PGM_H
#define PGM_H
#include <stdint.h>
#include "core/j3.h"
#define P_PGM   0xb1        /* free in stock and in ours (test_pgm.py: the booted registry) */
#define P_PGMCH 0xb3
#define PGM_STOCK 22u       /* the entries stock gives the EQ record (test_pgm.py): the two come after them */
#define PGM_COUNT (*(const uint16_t *)(0x24020088u + 0x1840u + 0x17b0u + 0xau))     /* the open project's EQ record's */

void pgm_register(void *table);                 /* the app's registration (chopmode_b2.c) */
void pgm_rows(void *list);                      /* Tools MIDI's two rows, last (monitor.c mon_rows) */
void pgm_set(uint32_t id, int32_t value);       /* one was turned (insedit.c ins_post_b2) */
void pgm_load(void *el, uint8_t *store);        /* a project's EQ record is read: its <params> (eqx.c, disk task) */
void pgm_look(uint8_t *j);

/* THE LOOK: not 0 = the project's EQ record holds something of ours (these two, MAC1 .. MAC4 and their slots) or may, or a macro is
   not at rest: pgm_look and mac_look run in every GUI frame. 0, two instructions a frame: the project has none. Set where one comes
   (GUI task): a project (macro.h mac_jump), a row turned (pgm_set), a macro moved (mac_set), its MOD page open (maclist.c), the
   first frame (mac_init); and mac_watch finds one that came another way as the readout is worked out. Only mac_look clears it. In struct pgm's
   last byte: the frame has that part of the J3 block at hand (wt_poll_b2) */
#define EQ_LOOK(j) (*(volatile uint8_t *)((uint8_t *)(uint32_t)(j) + J3_PGM + 7u))
static inline __attribute__((always_inline)) void pgm_frame(uint8_t *j)     /* (a frame with EQ_LOOK) */
{
    if (__builtin_expect(PGM_COUNT > PGM_STOCK, 0))
        pgm_look(j);
}
#endif
