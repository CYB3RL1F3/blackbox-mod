/*
 * The pad editing view's second pages (2.9, src/pads/page2.c). Flash bank 2, GUI task.
 *
 * Their state is the 4 bytes at J3_PAGE2 (j3.h), 0 from the boot on. Not saved: a page number, as stock's own.
 */
#ifndef PAGE2_H
#define PAGE2_H
#include <stdint.h>
#include "core/j3.h"

struct p2 {
    uint8_t up;             /* 0, or 1 + the page whose second page is up: 1 Main+, 3 LFO+. Set by a tab let go (p2_click)
                               and by nothing else; ccvis.c reads it too */
    uint8_t told;           /* `up` as it was when the knobs were last built, P2_FREE: Time was there, not Sync. Another
                               value now, and ccvis.c is told that they are new ones (the page number it goes by has not
                               moved) */
    uint8_t tabs;           /* 1: the view was rebuilt, p2_frame chooses the tab bar before the frame is drawn */
    uint8_t warned;         /* 1: Main+'s warning DELAY MEM FULL is on the screen */
};
#define P2_FREE 0x80u
_Static_assert(sizeof(struct p2) == 4u && J3_PAGE2 + 4u == J3_SQP + J3_SQP_BYTES, "J3_PAGE2's four bytes");

int p2_rows(void *list);                                /* chopmode_b2.c chop_rows_page: 1 = the list is a second page's */
void p2_click(uint8_t *view, unsigned id);              /* rename.c pn_notify_b2: a tab let go, before stock's */
int p2_knob(uint8_t *view, const uint16_t *msg);        /* ... Main+'s: a knob turned (its 0x6e, on its way to the app); */
int p2_select(uint8_t *view, const uint16_t *msg);      /* ... any page's: another knob or row selected (0x14e). Stock's is
                                                           in both */
void p2_built(uint8_t *view);                           /* rename.c pn_header_b2: the page's knobs are there */
void p2_mod_title(uint8_t *mod);                        /* seqpage.c sqp_msg: the MOD page was refreshed */
const char *p2_mod_name(const uint8_t *cell, unsigned id);      /* its title for a pad's setting that has one of ours, "MOD: Cutoff 2"; 0:
                                                           stock's own, from the registry's label (maclist.c) */
void p2_frame(uint8_t *j);                              /* wavetable_b2.c wt_poll_b2, once a GUI frame while a byte is set */
void p2_draw(uint8_t *view, const uint8_t *dc);         /* wavetable_b2.c padview_draw_b2: the words under Main+'s knobs */
void p2_fit(uint8_t *k);                                /* a big knob's value text has its place (ccvis.c: a heard value's) */
void ccv_pf(const uint8_t *view);                       /* ccvis.c: Main+'s grey needles, from p2_frame */
#endif
