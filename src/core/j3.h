/*
 * CYBERBOX's SDRAM block (j3.c): one permanent allocation at boot, after stretch.c's, for the rename state, the
 * Wavetable and Oscillator modes' bookkeeping (the tables' cache index, the voices, the fake source, the CPU guard) and
 * the Sequence Grid's clipboard, the empty pad screen's two buttons, the FX sends' modulation, FX3 / FX4 (fx34.c:
 * 12,800 bytes, 8 KB of it the flanger's line), MOD sequences (stepmod.h), the SEQ source's states (seqsrc.c) and the
 * MOD page's Seq / Glide rows (seqpage.c), the title bar's CPU / RAM readout (monitor.c), the Waveform screen's kept
 * layers (wtwave.c) and the macros (macro.h). 23,920 bytes (0x5d70): the tables themselves come from the firmware's heap,
 * and only while a pad plays one (wt_voice.c). Offsets inside it:
 */
#ifndef J3_H
#define J3_H
#include <stdint.h>

#define J3_RENAME 0x0000u                /* rename.c: struct rn_state (8 bytes) */
#define J3_SL 0x0008u                    /* saveload.h: its state's address, in J3_RENAME's unused tail too (2.8) */
#define J3_PF 0x000Cu                    /* padfx.h pf_state: struct pf's address, or 0 .. 2, in the same tail (2.9) */
#define J3_TOUCH 0x0010u                 /* touchload.c: struct tl (16 bytes), in J3_RENAME's unused tail too */
#define J3_CCVIS 0x0020u                 /* ccvis.c: struct ccv, in J3_RENAME's unused tail (rename.c checks the two */
#define J3_CCVIS_BYTES 0x20u             /* never meet) */
#define J3_WT 0x0040u                    /* wavetable.c: its own layout from here */
#define J3_WT_BYTES 0x08f0u              /* wt_voice.h WTA_END (wt_voice.c checks it is exactly that) */
#define J3_SEQCLIP (J3_WT + J3_WT_BYTES) /* seqclip.c / seqclip_b2.c: struct sc, the grid's clipboard */
#define J3_SEQCLIP_BYTES 0xc0u
#define J3_GRPBTN (J3_SEQCLIP + 0xbcu)     /* grp_ui.c: the button pressed on the Pads' LOAD / SAVE page (its last word, 2.10) */
#define J3_SENT (J3_GRPBTN + 2u)           /* seqfile.c: how many of the 16 sequences came in a project's order (u8) */
#define J3_RECBTN (J3_SEQCLIP + J3_SEQCLIP_BYTES) /* emptypad.c: the Record view's Osc and Wavetable buttons, */
#define J3_RECBTN_BYTES 0x140u                     /* two stock buttons of 0xa0 bytes (built with bank 2 live only) */
#define J3_FXS (J3_RECBTN + J3_RECBTN_BYTES) /* fxsend.c: the FX sends' modulation (struct fxs) */
#define J3_FXS_BYTES 0x2e0u
#define J3_FXS_LFO34 0x10u                  /* struct fxs: lfo34 / seq34, which fx34.c reads (2.5) */
#define J3_FXS_SEQ34 0x5cu
#define J3_FXS_LFO 0x0u                     /* ... and lfo / seq (2.7) */
#define J3_FXS_SEQ 0x58u
#define J3_FX34 (J3_FXS + J3_FXS_BYTES)       /* fx34.c: FX3 / FX4's state and the flanger's line (2.5: their buses in DTCM, fx34.h; 4 KB spare here) */
#define J3_FX34_G (J3_FX34 + 8u)              /* its sends' gains, float [2][16] (FX3 / FX4, pad), which liverec_eng.c reads (2.7) */
#define J3_FX34_BYTES 0x3200u
#define J3_EUCLID_BYTES 0x400u                 /* euclid.c: struct euclid, in the last 1 KB of FX34's spare (2.5) */
#define J3_EUCLID (J3_FX34 + J3_FX34_BYTES - J3_EUCLID_BYTES)
#define J3_PGM (J3_EUCLID + 0x350u)             /* pgm.c: struct pgm, between struct euclid and stepmod.c's struct smq */
#define J3_PGM_BYTES 8u                        /* (euclid.c checks that it fits there) (2.12) */
#define J3_RTUI_BYTES 0x200u                   /* stepmod.c: the ratchet knob and the split blocks (struct rtui), just below */
#define J3_RTUI (J3_EUCLID - J3_RTUI_BYTES)     /* struct euclid, also in FX34's spare (2.6) */
#define J3_RTPLAY_BYTES 0x600u                 /* ratchet_play.c: struct rt, the ratchets' pending hits, in FX34's spare */
#define J3_RTPLAY (J3_RTUI - J3_RTPLAY_BYTES)   /* below the ratchets' drawing (J3_RTUI) */
#define J3_LREC_BYTES 0x100u                   /* liverec.h: LIVE REC's state (struct lr_state), in FX34's spare */
#define J3_LREC (J3_RTPLAY - J3_LREC_BYTES)     /* below the ratchets' pending hits (2.6) */
#define J3_WTLIVE_BYTES 0x40u                  /* wt_voice.c: struct wt_live, the Wavetable rows' live state, */
#define J3_WTLIVE (J3_LREC - J3_WTLIVE_BYTES)   /* in FX34's spare below LIVE REC's (2.6) */
#define J3_BIGP (J3_WTLIVE + 0x3cu)             /* bigproj.c: what a project load has to say (4 bytes), in struct wt_live's unused tail (2.10) */
#define J3_FXEDIT_BYTES 0x40u                  /* fxedit.h: struct fxedit, the FX edit steps' state (2.6), */
#define J3_FXEDIT (J3_WTLIVE - J3_FXEDIT_BYTES) /* in FX34's spare below the Wavetable rows' */
#define J3_SEQX_BYTES 0x240u                   /* seqsrc.c: the FX sends' SEQ states 8..31 (2.7: 24 x 24 bytes), */
#define J3_SEQX (J3_FXEDIT - J3_SEQX_BYTES)     /* in FX34's spare below the FX edit steps' state */
#define J3_WTMEMO_BYTES 0x98u                  /* wt_dsp.c: struct wt_lvm, the Wavetable notes' levels kept (2.7), */
#define J3_WTMEMO (J3_SEQX - 8u - J3_WTMEMO_BYTES) /* in FX34's spare below the sends' extra SEQ states; the 8 bytes
                                                  between: scr.h J3_SCR, where SCRIPT's block is (2.13) */
#define J3_STEPMOD (J3_FX34 + J3_FX34_BYTES) /* stepmod.h: MOD sequences (struct stepmod: the mask, each one's clock, */
#define J3_STEPMOD_BYTES 0x200u               /* the MOD editor's state and its two vtables) */
#define J3_SEQSRC (J3_STEPMOD + J3_STEPMOD_BYTES) /* seqsrc.c: the SEQ modulation source's states (struct seqsrc) */
#define J3_SEQSRC_BYTES 0x3d0u
#define J3_SQP (J3_SEQSRC + J3_SEQSRC_BYTES)     /* seqpage.c: the MOD page's Seq / Glide rows (struct sqp) */
#define J3_SQP_BYTES 0x70u
#define J3_PAGE2 (J3_SQP + 0x6cu)         /* page2.h: struct p2 (4 bytes), in struct sqp's unused tail (2.9) */
#define J3_MON (J3_SQP + J3_SQP_BYTES)    /* monitor.c: the title bar's CPU / RAM readout (struct mon; 0x30 since */
#define J3_MON_BYTES 0x30u                /* its peaks, which also put J3_BYTES back on 2.4's 16 mod 32, below) */
#define J3_WVIEW (J3_MON + J3_MON_BYTES)  /* wtwave.c: the Waveform screen's layers, kept (struct wview) */
#define J3_WVIEW_BYTES 0x1090u
#define J3_MAC (J3_WVIEW + J3_WVIEW_BYTES) /* macro.h: MAC1 .. MAC4 (struct mac) (2.12; 0x560 before 2.13) */
#define J3_MAC_BYTES 0x660u
#define J3_BYTES (J3_MAC + J3_MAC_BYTES)
/* The permanent allocator rounds to 16 bytes and the block starts at 16 mod 32 (stock's allocations before it), so a
   size of 16 mod 32 keeps every allocation after it - FUN_08070bf4's 615 x 2 32 KB sample-stream buffers among them -
   on a 32-byte boundary, as in stock and 2.4 (2.5's 0x5700 put them at 16 mod 32) */
_Static_assert(J3_BYTES % 32u == 16u, "J3_BYTES keeps the allocations after the J3 block on stock's 32-byte phase");

/* where the block's address is kept: in master.c's block (master_block), the word after stretch.c's. j3.c and bank 2's
   own lookup (padshape.c j3_block_b2, which cannot call into the cave) both read it from here */
#define J3_PTR_OFFSET (0x56800u + 0x3e104u)

uint8_t *j3_block(void); /* 0 until the boot allocation has run (or if it failed) */

#endif
