/*
 * The Wavetable and Oscillator modes' part of CYBERBOX's SDRAM block (j3.h J3_WT): offsets in it, and what bank 1 calls
 * in bank 2. The tables themselves are not in it: each is a block of the firmware's SDRAM heap, taken while a pad plays
 * it (wt_voice.c), so a project without Wavetable pads costs this block and nothing more. The Oscillator needs no table.
 */
#ifndef WT_VOICE_H
#define WT_VOICE_H
#include <stdint.h>

#define WT_VOICES 32       /* the class-A voice pool: 32 x 0x540 (pad + 0x24) */
#define WTA_CACHE 0x0000u  /* struct wt_cache (wt.h): which table each slot holds, and its block */
#define WTA_PLAY 0x0058u   /* 8 bytes after it (wt_play.h): the audio block a note of ours last sounded in, and the
                              pads whose notes sounded in it - the Pads screen's playing state */
#define WTA_HEAP 0x0060u   /* struct wt_heap (wt_voice.c): the handshake with the disk task, blocks going back */
#define WTA_SHAPE 0x0098u  /* struct wts_state (wtshape.c): what the pad page's header last asked to be drawn */
#define WTA_SHAPE_BYTES 4u /* (wt_voice.c checks struct wt_heap ends before it, wtshape.c that its state fits) */
#define WTA_IDX 0x009cu    /* 4 bytes (wt_voice.c osc_wt): where P_OSC and P_WT sit in a store, by its kind */
#define WTA_SRC 0x00a0u    /* the fake source, 0x34 bytes, 4-aligned */
#define WTA_GUARD 0x00d4u  /* struct wt_guard (wt_voice.c): the Oscillator and Wavetable voices' CPU budget */
#define WTA_SLOTS 0x00f0u  /* WT_VOICES slots of WTA_SLOT_BYTES: a Wavetable or an Oscillator note each */
#define WTA_SLOT_BYTES 0x40u
#define WTA_END (WTA_SLOTS + WT_VOICES * WTA_SLOT_BYTES) /* 0x8f0 (j3.h J3_WT_BYTES): j3.c zeroes it at boot */

/* bank 2 (wt_voice.c), reached only with b2_live() */
void *wt_source(uint8_t *area, uint32_t pad_id, const void *stream); /* the fake source for a Wavetable or an
                                                                        Oscillator pad, else 0 */
int wt_voice_read(uint8_t *area, float rate, const uint8_t *pad, uint8_t *voice, int n, int offset, uint8_t *out);
/* 1 = the note has ended: kill its envelope */
void wt_gui_step(uint8_t *area);            /* GUI task, a frame: take / draw / give back what the pads want */
void wt_fileop_idle(uint8_t *area);         /* ... a pass that runs none (saveload.h): hold and busy off */
int wt_heap_in(uint8_t *area);              /* disk task, outside a command: 1 = the heap is its until wt_fileop_idle */
void wt_live_pass(uint8_t *area);           /* disk task: a pass without wt_fileop, a script is being read (2.13) */
int wt_fileop(uint8_t *area, uint8_t *mgr); /* disk task, before each file command step: 1 = not now (the tables are
                                               on their way back to the heap, or the GUI is in its step) */
void wt_rescue(uint8_t *area);              /* the permanent allocator ran into the heap: every block that can safely
                                               go back, at once */

/* bank 2 only (padshape.c), GUI task, never inside wt_gui_step: a screen's read of a drawn table. wt_table_in gives the
   table's data, or 0 (not drawn whole, or the blocks are going back), and holds the disk task off the blocks (the
   handshake's gui_in) until wt_table_out; nothing between the two may call stock (the permanent allocator above all). */
const int16_t *wt_table_in(uint8_t *area, int table);
void wt_table_out(uint8_t *area);
int wt_pad_table(const uint8_t *store); /* the table a pad's settings store plays (0..19), or -1: not a Wavetable
                                           pad (the engine's own rule) */
struct osc_params;
int wt_pad_osc(const uint8_t *store, struct osc_params *p); /* an Oscillator pad's Shape (0: not one, the engine's own
                                             rule, which wins over P_WT); p (not 0): its note's settings as the engine
                                             starts a note with them (osc.h; detune and seed 0, the caller's) */
void wts_poll(uint8_t *area);                               /* wtshape.c: the pad page's header, once a GUI frame (end of wt_gui_step) */

#endif
