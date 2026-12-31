/*
 * The MOD page of a macro (macro.h): what its two files share. maclist.c: its header, the way in and out, the list of
 * what the macro moves; maclfo.c (2.13): the "..." of a Source row that says LFO and the page behind it. Original
 * 1010music Blackbox, firmware 3.1.9.
 */
#ifndef MACLIST_H
#define MACLIST_H
#include "macro/macro.h"

/* struct mac_list head: the view is any other page's, a macro's MOD page, its list, its LFO's page */
enum { HEAD_STOCK, HEAD_MOD, HEAD_LIST, HEAD_LFO };
/* .. ask: a button let go: done in the next frame, not inside its own release */
enum { ASK_NOTHING, ASK_OPEN, ASK_CLOSE, ASK_NEXT, ASK_LFO };

/* the MOD view's list widget (seqpage.c) */
#define M_LIST       0x5b0u
#define LIST_VT      0x080f135cu   /* stock's vtable; not while a list of ours is up or a row has its "..." */
#define W_SHUT       0x30u         /* a widget's byte: not drawn, not touched */

/* the LFO's page (maclfo.c), of macro 0 .. 3 */
/* .. in the list's place; 0: there is no memory for it, nothing done */
int mac_page_open(uint8_t *block, uint8_t *view);
/* .. the list there again */
void mac_page_shut(uint8_t *block, uint8_t *view);
/* .. its four knobs set to the macro's settings */
void mac_page_show(uint8_t *block, unsigned macro);
/* .. a frame: the settings may have moved elsewhere (a project came) */
void mac_page_frame(uint8_t *block, unsigned macro);
/* .. an encoder turned */
void mac_page_turn(uint8_t *block, unsigned encoder, int32_t by);
/* .. a message to the view; 1: it was the page's and goes no further */
int mac_page_message(uint8_t *block, unsigned macro, const uint16_t *message);
#endif
