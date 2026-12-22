/*
 * CYBERBOX's SDRAM block (j3.c): one permanent allocation at boot, after stretch.c's, for the rename state, the
 * Wavetable and Oscillator modes' bookkeeping (the tables' cache index, the voices, the fake source, the CPU guard) and
 * the Sequence Grid's clipboard, the empty pad screen's two buttons, the FX sends' modulation and FX3 / FX4 (fx34.c:
 * 12,800 bytes, 8 KB of it the flanger's line). 16,400 bytes: the tables themselves come from the firmware's heap, and only while a pad
 * plays one (wt_voice.c). Offsets inside it:
 */
#ifndef J3_H
#define J3_H
#include <stdint.h>

#define J3_RENAME 0x0000u                /* rename.c: struct rn_state (8 bytes) */
#define J3_TOUCH 0x0010u                 /* touchload.c: struct tl (16 bytes), in J3_RENAME's unused tail too */
#define J3_CCVIS 0x0020u                 /* ccvis.c: struct ccv, in J3_RENAME's unused tail (rename.c checks the two */
#define J3_CCVIS_BYTES 0x20u             /* never meet) */
#define J3_WT 0x0040u                    /* wavetable.c: its own layout from here */
#define J3_WT_BYTES 0x08f0u              /* wt_voice.h WTA_END (wt_voice.c checks it is exactly that) */
#define J3_SEQCLIP (J3_WT + J3_WT_BYTES) /* seqclip.c / seqclip_b2.c: struct sc, the grid's clipboard */
#define J3_SEQCLIP_BYTES 0xc0u
#define J3_RECBTN (J3_SEQCLIP + J3_SEQCLIP_BYTES) /* emptypad.c: the Record view's Osc and Wavetable buttons, */
#define J3_RECBTN_BYTES 0x140u                     /* two stock buttons of 0xa0 bytes (built with bank 2 live only) */
#define J3_FXS (J3_RECBTN + J3_RECBTN_BYTES) /* fxsend.c: the FX sends' modulation (struct fxs) */
#define J3_FXS_BYTES 0x2e0u
#define J3_FX34 (J3_FXS + J3_FXS_BYTES)       /* fx34.c: FX3 / FX4's buses, state and the flanger's line */
#define J3_FX34_BYTES 0x3200u
#define J3_BYTES (J3_FX34 + J3_FX34_BYTES)

/* where the block's address is kept: in master.c's block (master_block), the word after stretch.c's. j3.c and bank 2's
   own lookup (padshape.c j3_block_b2, which cannot call into the cave) both read it from here */
#define J3_PTR_OFFSET (0x56800u + 0x3e104u)

uint8_t *j3_block(void); /* 0 until the boot allocation has run (or if it failed) */

#endif
