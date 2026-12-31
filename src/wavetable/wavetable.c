/*
 * The Wavetable and Oscillator pad modes: their bank-1 part. Original 1010music Blackbox, firmware 3.1.9. The engines
 * (wt_dsp.c, osc_dsp.c, wt_voice.c) are in bank 2 and reached only with bank 2 live; what stock itself calls stays here,
 * small:
 *  - the sample lookup at voice start (bl FUN_08055054 @0x080588ca, stock's own argument order: pool, pad id, note,
 *    velocity, [sp] = where the voice keeps its source): a Wavetable or Oscillator pad gets the fake source, whose
 *    stream stock calls at every note start of its voice (wavetable_b2.c);
 *  - once a GUI frame (theme.c), the tables: taken from the heap, drawn (a part of a frame at most), given back;
 *  - the disk task's file command step: the tables go back to the heap before a command that uses it (wt_voice.c);
 *  - the permanent allocator's crash branch: the tables go back to the heap instead of the hang;
 *  - the pad editing view's draw: the header's wave (wtshape.c).
 * Four of them - wt_find, wt_poll, padview_draw and file_step's file_cmd - are stubs of rename_thunk.S's shared
 * dispatcher since bank 1 had to shrink (cave.ld.in): with bank 2 live their bodies in wavetable_b2.c, else the
 * stock call each replaced, exactly as the C hooks here did. The fake source's stream went up with them.
 * filter.c's voice_read sends a voice whose source carries that stream to wt_voice_read.
 */
#include <stdint.h>
#include "core/j3.h"
#include "wavetable/wt_voice.h"

#define HEAP_TOP     (*(volatile uint32_t *)0x24000088u)
#define PERM_LOW     (*(volatile uint32_t *)0x2400008cu)

int b2_live(void);                                      /* cpu.c */
void b2_load_poll(void);                                /* b2load.c */
void file_cmd(void *mgr);                               /* rename_thunk.S: wavetable_b2.c file_cmd_b2 with bank 2 live,
                                                           else stock's step FUN_08092f5c */

/* wt_find (voice start's lookup), wt_poll (theme.c's, once a GUI frame) and padview_draw (the pad editing view's draw,
   vtable word 0x080f1288, patches/slice.py) are rename_thunk.S's stubs: wavetable_b2.c has their bodies */

/* The disk task's loop calls the file command step from three places (patches/master.py): the card loader has its look
   (b2load.c), then file_cmd: with bank 2 live the Wavetable's blocks go back to the heap before a command that uses
   it - the step waits a pass or two for that - and the step runs as it would have (wavetable_b2.c); without, stock's
   step. */
void file_step(void *mgr)
{
    b2_load_poll();
    file_cmd(mgr);
}

/* FUN_0804436c ran into the heap (wavetable_thunk.S, from its crash branch): with bank 2 live, the Wavetable's blocks
   go back; 1 if the allocation fits now (it is already made: the bottom was moved before the test), 0 = stock's hang */
int perm_rescue(void)
{
    uint8_t *j = b2_live() ? j3_block() : 0;
    if (j)
        wt_rescue(j + J3_WT);
    return PERM_LOW <= HEAP_TOP;
}
