/*
 * The Wavetable and Oscillator pad modes: bank 2's half of wavetable.c's hooks. Original 1010music Blackbox, firmware
 * 3.1.9. Flash bank 2, leaf code: it calls stock only (at fixed addresses) and bank 2.
 *
 * WHY HERE. Bank 1 has to stay under the size the SD installer verifies (cave.ld.in), so the code these hooks run
 * only with bank 2 live moved up here, unchanged. Each hook in bank 1 is now a stub of rename_thunk.S's shared
 * dispatcher: with bank 2 live (b2_live) its body below, otherwise the stock function it replaced, with every argument
 * register, the stack and lr as the caller left them - what the C hooks did, which asked b2_live and went to stock's
 * call without it:
 *  - wt_find       voice start's sample lookup (bl FUN_08055054 @0x080588ca)     -> wt_find_b2, else FUN_08055054
 *  - wt_poll       theme.c's compose hook, once a GUI frame                      -> wt_poll_b2 (and fxsend.c's
 *                  fxs_frame), else stock's "return 0"
 *  - padview_draw  the pad editing view's draw (vtable word 0x080f1288)          -> padview_draw_b2, else FUN_080aeaf8
 *  - file_cmd      the disk task's file command step, after the card loader      -> file_cmd_b2, else FUN_08092f5c
 *                  (wavetable.c file_step: the loader stays in bank 1, which it must, as it writes this bank)
 * j3() below is bank 1's j3_block as these hooks called it: master_block switched backup SRAM on first (od.c
 * bkp_enable: its clock, backup-domain writes; done here as live_b2.c does it), then the block's checks, which are
 * j3_block_b2's (padshape.c; test_wtwave.py holds the two to each other). test_imagesize.py runs them with the clock off.
 *
 * THE FAKE SOURCE'S STREAM (from wavetable.c too). Stock calls its info / rate / channels at every note start of a
 * voice whose source is wt_source's fake one: a source only wt_find_b2 hands out, so only with bank 2 live, and b2_live
 * never goes back to "no" within a boot (cpu.c; the card loader erases and programs the payload only when it is not
 * live). The answers are the same as before: ready, 0x10000000 frames, 6000 Hz, 2 channels (so the voice stays stereo
 * through FUN_08055bb8), reads as silence. Its unused slots are stock's own "return 0" (0x080708f4). Shape: stock's
 * stream vtable 0x080e9604, 11 slots. filter.c's voice_read knows these voices by it (an address compare: nothing in
 * bank 2 is read there).
 */
#include <stdint.h>
#include "core/j3.h"
#include "pads/padshape.h"
#include "wavetable/wt_voice.h"
#include "liverec/liverec.h"
#include "scripts/scr.h"            /* SCRIPT: scr_disk, scr_slots, scr_frame */
#include "scripts/scr_ui.h"         /* scru_frame: its Script rows */
#include "files/saveload.h"
#include "pads/gridorder.h"      /* gord_frame: the 4 x 4 grids in the order TOOLS asks for */
#include "padfx/padfx.h"          /* pf_frame: the pad filter's and delay's settings */
#include "midi/pgm.h"            /* pgm_frame: a project's Program Change */
#include "macro/macro.h"          /* mac_look: MAC1 .. MAC4 */
#include "pads/page2.h"          /* p2_frame, p2_draw: the pad view's second pages */

void bp_step(uint8_t *mgr, uint8_t *j);   /* bigproj.c */

_Static_assert(J3_PF == J3_SL + 4u && !(J3_SL & 7u), "wt_poll_b2 reads the two in one load");
#define FN(addr) ((addr) | 1u)
typedef int (*lookup_fn)(void *pool, uint32_t pad_id, int note, int vel, void **out);
#define fw_lookup    ((lookup_fn)FN(0x08055054))                        /* the pad's sample */
#define fw_draw_kids ((void (*)(uint8_t *, const uint8_t *))FN(0x080aeaf8))   /* a view's draw: its children */
#define STUB0        ((const void *)0x080708f5)                         /* stock: movs r0, #0; bx lr */
#define RCC_AHB4ENR  (*(volatile uint32_t *)0x580244e0u)
#define BKPRAMEN     (1u << 28)
#define PWR_CR1      (*(volatile uint32_t *)0x58024800u)
#define DBP          (1u << 8)

/* bank 1's j3_block (master_block: od.c bkp_enable, then the checks), as these hooks had it */
static uint8_t *j3(void)
{
    if (!(RCC_AHB4ENR & BKPRAMEN)) {
        RCC_AHB4ENR |= BKPRAMEN;
        (void)RCC_AHB4ENR;
    }
    if (!(PWR_CR1 & DBP))
        PWR_CR1 |= DBP;
    return j3_block_b2();
}

static int s_read(const void *self, int64_t pos, int handle, float *l, float *r, int n)
{
    (void)self, (void)pos, (void)handle;
    for (int i = 0; i < n; i++) {
        if (l)
            l[i] = 0.0f;
        if (r)
            r[i] = 0.0f;
    }
    return n;
}

static void s_info(int32_t ret[2], const void *self, int handle)
{
    (void)self, (void)handle;
    ret[0] = ret[1] = 0;                                /* ready; length 0 = stock's 0x10000000 */
}

static uint32_t s_rate(const void *self, int handle)
{
    (void)self, (void)handle;
    return 6000u;                                       /* never 0: a voice at rate 0 is never freed */
}

static uint32_t s_chan(const void *self, int handle)
{
    (void)self, (void)handle;
    return 2u;
}

static const void *const wt_stream_vt[11] = {STUB0, STUB0, (const void *)s_read, STUB0, STUB0, (const void *)s_info,
                                             (const void *)s_rate, STUB0, (const void *)s_chan, STUB0, STUB0};
const void *const wt_stream[1] = {wt_stream_vt};       /* the stream object: its vtable first */

/* voice start's sample lookup: same arguments, same answer (a Wavetable or Oscillator pad: the fake source) */
#define PF_OF(j) ((const struct pf *)(*(const uint32_t *)((j) + J3_PF) & ~PF_DOZE))
int wt_find_b2(void *pool, uint32_t pad_id, int note, int vel, void **out)
{
    uint8_t *j = j3();
    void *src = j ? wt_source(j + J3_WT, pad_id, wt_stream) : 0;
    if (!src) {
        const unsigned g = j ? PF_GATE(j) & (PF_REV | PF_GRN) : 0u;
        if (g) {                                       /* (either: struct pf is there, padfx.h pf_state) */
            if (__builtin_expect(g != PF_REV, 0))
                gr_find(PF_OF(j), pad_id);                    /* grain.c: its grains are ours */
            if (__builtin_expect(g != PF_GRN, 1))
                rv_find(PF_OF(j), pad_id, note, vel, (const uint8_t *)out - 0xcu);     /* revmod.c: the note's side (out: its voice's source) */
        }
        return fw_lookup(pool, pad_id, note, vel, out);
    }
    *out = src;
    return 1;
}

/* once a GUI frame: the tables taken from the heap, drawn (a part of a frame at most), given back */
void ccv_frame(void);   /* ccvis.c: the pad view's knobs follow the MIDI controllers */
void fxs_frame(void);   /* fxsend.c: the FX grid's "...", the MOD page they open, a CC moving a send */
void fx34_frame(void);  /* fx34.c: the FX grid's FX 3 / FX 4 page, rows 3 / 4's settings */
void sqp_frame(uint8_t *j); /* seqpage.c: the MOD page's Seq / Glide rows (j: the J3 block, as below) */
void padcol_frame(void); /* padcol_draw.c: a coloured pad's playing shade on the Mixer and the FX grid */
void mon_frame(uint8_t *j); /* monitor.c: the title bar's CPU / RAM readout */
void cca_frame(void);   /* ccabs.c: a CC slot moves its knob */

/* The J3 block is looked up once, first: backup SRAM's clock and write access are on from the boot hook (master.c
   master_alloc -> od.c bkp_enable) and nothing turns them off (master.c MB_CACHE: every store to either register is an
   orr), so j3()'s switches are asked only if the block is not found (2.8: this runs every frame), and the block's
   address is written at boot only (j3.c j3_alloc): the frame's callees get the same block they looked up themselves.
   LIVE REC: lr_frame returns at once while there is no pool (LREC not used since the start), so it is asked only once
   there is one; liverec_ui.c's per-frame work runs from sqp_frame (lrui_marks), its lrui_frame has nothing to do. */
static __attribute__((noinline)) void poll_bare(void)      /* no J3 block (never) */
{
    fxs_frame();
    fx34_frame();
    sqp_frame(0);
    padcol_frame();
    gord_frame();
    cca_frame();
    ccv_frame();
}

/* a frame with something of 2.9 in use (pf: padfx.h's word at J3_PF, not 0) */
static __attribute__((noinline)) void poll_pf(uint8_t *j, uint32_t pf)
{
    if (!(pf & PF_DOZE) || pf == PF_ASKED || pf_stirs(pf) || pf_moved(pf) ||     /* (asleep: no pad has its filter or its */
        (j[J3_PAGE2] == 1u && pf_shown()))                    /* delay in use, and its needles are not on screen) */
        pf_frame(j);
    cca_frame();
    if (*(const uint32_t *)(j + J3_PAGE2))
        p2_frame(j);        /* after cca_frame: a needle goes with the knob a CC moves */
    ccv_frame();
}

void wt_poll_b2(void)
{
    uint8_t *j = j3_block_b2();
    if (!j && !(j = j3())) {        /* (its clock off: switched on, as ever: test_imagesize.py) */
        poll_bare();
        return;
    }
    uint8_t *k = j + 0x3000u;       /* one base for LIVE REC's pool, EQ_LOOK and SCRIPT's block */
    __asm__("" : "+r"(k));
    if (((const struct lr_state *)(k + (J3_LREC - 0x3000u)))->pool)
        lr_frame();     /* liverec_eng.c: the LIVE REC lanes' life, before anything reads them this frame */
    fxs_frame();
    fx34_frame();       /* after fxs_frame: it wraps the grid's vtable fxs_frame put in (its notify / message slots
                           first, then fxsend.c's) */
    sqp_frame(j);       /* after fxs_frame: a MOD page it opened gets its SEQ rows in the same frame; LREC's Source
                           row, Take row and knob labels with them (liverec_ui.c) */
    padcol_frame();
    gord_frame();
    wt_gui_step(j + J3_WT);
    mon_frame(j);
    if (__builtin_expect(EQ_LOOK(k - 0x3000u), 0)) {
        pgm_frame(j);
        mac_look(j);
        if (scr_block(k - 0x3000u)) {
            scr_slots();    /* scr_eng.c: it keeps EQ_LOOK on, a load, a paste, UNDO .. may move them at any time */
            scr_frame();    /* scr_xml.c: what there is to tell */
            scru_frame();   /* scr_ui.c: the Script rows */
        }
    }
    const uint64_t both = *(const uint64_t *)(j + J3_SL);      /* (J3_SL and J3_PF: one load) */
    uint8_t *sl = (uint8_t *)(uint32_t)both;
    if (sl)
        sl_frame(sl);       /* saveload.c: a .clip / .seq under way (none ever: no block) */
    const uint32_t pf = (uint32_t)(both >> 32);
    if (__builtin_expect(pf != 0u, 0)) {               /* something of 2.9 was used (padfx.h) */
        poll_pf(j, pf);
        return;
    }
    cca_frame();        /* before ccv_frame: it reads what this has set (ccabs.h cca_gen) */
    ccv_frame();
}

/* the disk task's file command step: the Wavetable's blocks go back to the heap before a command that uses it - the
   step waits a pass or two for that - and the step runs as it would have */
void file_cmd_b2(void *mgr)
{
    lr_fileop((const uint8_t *)mgr);   /* liverec_eng.c: a project load next cancels a take and frees the lanes */
    uint8_t *j = j3();
    uint8_t *sl = j ? *(uint8_t *const *)(j + J3_SL) : 0;
    if (sl)
        ++*(volatile uint32_t *)(sl + SL_PASS);   /* clipfile.c: a pass of the disk task's loop */
    if (sl_fileop((uint8_t *)mgr)) {   /* saveload.c: a .clip / .seq still lets go of what this command replaces */
        wt_fileop_idle(j + J3_WT);     /* (its state is found through the J3 block: there is one) */
        return;
    }
    if (j && __builtin_expect(scr_block(j) != 0, 0) && scr_disk()) {
        wt_live_pass(j + J3_WT);       /* scr_load.c: a script is being read, a command waits for its end */
        return;
    }
    if (!j || !wt_fileop(j + J3_WT, (uint8_t *)mgr))
        if (!sl_cmd((uint8_t *)mgr))   /* ours (SL_CMD), else stock's */
            bp_step((uint8_t *)mgr, j); /* bigproj.c: stock's step, and what a project that could not be read leaves */
}

/* the pad editing view's draw: stock's (its children), then the header's wave (wtshape.c) */
void padview_draw_b2(uint8_t *view, const uint8_t *dc)
{
    fw_draw_kids(view, dc);
    wts_header_draw(view, dc);
    p2_draw(view, dc);             /* page2.c: the words under Main+'s knobs */
    lrui_padview_draw(view, dc);   /* liverec_ui.c: an LREC knob's label state */
}
