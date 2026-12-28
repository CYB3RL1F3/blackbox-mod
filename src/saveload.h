/*
 * CYBER2.8: one pad saved as / loaded from a .clip file, one sequence as a .seq file. Flash bank 2 only: without its
 * bank 2 the unit has neither, and stock ignores the two command kinds below.
 *
 *   saveload_ui.c  GUI task   the buttons, the browser with its two filters, the naming keyboard, the messages
 *   saveload.c     GUI, disk  one request at a time: the queue, the Wavetable hand-shake, the names, the file itself
 *   fragxml.c      disk       savexml.c's own writer text (savexml.inc), compiled a second time for bank 2
 *   clipfile.c     GUI, disk  what a .clip holds; the pad's replacement
 *   seqfile.c      GUI, disk, audio   what a .seq holds; the exchange at the loop start; its UNDO
 *
 * A file is a small preset.xml: <document><session version="2"> and the pad's / the sequence's own <cell>s, every value
 * written (a project leaves CYBERBOX's defaults out; a file kept for years must not change if a default does). The
 * project's own save is untouched.
 *
 * STATE: SL_BYTES of permanent SDRAM taken at the first use (sl_state), its address in the J3 block's word J3_SL (0 at
 * boot). Never used: nothing taken, nothing changed.
 */
#ifndef SAVELOAD_H
#define SAVELOAD_H
#include <stdint.h>
#include "j3.h"

#define SL_BTN   0x000u         /* emptypad.c: the Record view's CLIP button (a stock button, 0xa0 bytes) */
#define SL_CORE  0x0a0u         /* saveload.c */
#define SL_UI    0x300u         /* saveload_ui.c */
#define SL_CLIP  0x700u         /* clipfile.c */
#define SL_PASS  0x8fcu         /* ... its last word: passes of the disk task's file command step (wavetable_b2.c file_cmd_b2) */
#define SL_SEQ   0x900u         /* seqfile.c (its big part, the holding patterns, is a permanent block of its own) */
#define SL_UI2   0xb00u         /* saveload_ui.c: the browser's folders */
#define SL_BYTES 0xe00u

enum { SL_K_CLIP, SL_K_SEQ };   /* what: a pad (id row << 4 | col), a sequence (id 0x100 | row << 4 | col) */
enum { SL_SAVE, SL_LOAD };
enum {
    SL_OK,                      /* done */
    SL_WAIT,                    /* under way (a .seq: until the loop's start; a clip: until the bar) */
    SL_E_BUSY,                  /* another save / load, or a project load / Pack / Clean, is under way */
    SL_E_ROOM,                  /* not enough free memory now */
    SL_E_CARD,                  /* no card, or it did not read / write */
    SL_E_FULL,                  /* the card is full (the cut file is deleted) */
    SL_E_BAD,                   /* not a .clip / .seq, or a broken one: nothing was touched */
    SL_E_WAV,                   /* a WAV is not on the card: name = the first one, more = how many others. Nothing was touched */
    SL_E_ZONES                  /* a Multisample with more zones than the project has free. Nothing was touched */
};

struct sl_res {
    uint8_t kind, op, status, _r;
    uint16_t id, more;
    char name[256];             /* a save: the file's own name as written ("Bass 2.clip"); SL_E_WAV: the WAV's path; else
                                   the file's, without its folder (of a load that waited: its first 71 characters) */
};

/* ---- saveload.c. GUI task unless it says otherwise */
uint8_t *sl_state(int take);    /* the SL_BYTES block, 0 = none (take: take it now if it can be) */
void *sl_perm(uint32_t bytes);  /* permanent memory, zeroed (a whole number of words) */
int sl_save(unsigned kind, unsigned id, const char *folder, const char *stem); /* the thing as it is now -> folder\stem.clip
                                   / .seq, " 2", " 3" after the stem if taken, the folder made if missing. SL_WAIT: started
                                   (the end comes from sl_result), or an SL_E_* at once */
int sl_load(unsigned kind, unsigned id, const char *path);                     /* the same for a load */
int sl_big(void);               /* a project load, Pack or Clean is queued, runs, or its answer waits */
int sl_result(struct sl_res *r);/* 1 = something ended (once each), r = how. Asked every frame: nothing new starts until the
                                   last one is taken */
int sl_busy(void);              /* a save / load is under way (a load that waits for its loop start or bar is not: sl_waiting;
                                   it ends in sl_result like any, and a save / load may start meanwhile, but no second
                                   load of its kind: SL_E_BUSY) */
int sl_waiting(unsigned kind, unsigned id); /* this pad / sequence has a loaded file waiting to start */
void sl_frame(uint8_t *st);     /* once a GUI frame while the block exists (wavetable_b2.c wt_poll_b2) */
int sl_fileop(uint8_t *mgr);    /* disk task, each pass before wt_fileop (file_cmd_b2): 1 = stock's step waits for the next pass */
int sl_cmd(uint8_t *mgr);       /* disk task, after wt_fileop let the step run: 1 = the command was ours and is done */
#define SL_CMD 0x1au            /* our one command kind in the disk task's queue (stock ignores 0x1a..0x1f) */

/* ---- fragxml.c: disk task, on a printer sl_cmd has opened (it prints into memory; sl_put, saveload.c, sends that on to
   the file at every element, every byte counted) */
void sl_put(void *prn, int all);
void fx_open(void *prn, const char *name);
void fx_close(void *prn);
void fx_str(void *prn, const char *name, const char *value);
void fx_int(void *prn, const char *name, int32_t v);
void fx_params(void *prn, uint8_t *cell);
void fx_mods(void *prn, uint8_t *cell);
void fx_sequence(void *prn, uint8_t *seq, int row, int column, int layer, int sub);

/* ---- clipfile.c and seqfile.c: the same six, called by saveload.c */
int cf_snap(unsigned id);       /* GUI: the pad as it is now, copied for the disk task. SL_OK or SL_E_* */
int sf_snap(unsigned id);
void cf_write(void *prn);       /* disk: its <cell>s, inside <session> */
void sf_write(void *prn);
int cf_read(const char *path, struct sl_res *r, uint16_t *pass); /* disk, the Wavetable's hold on: read and checked, nothing
                                   touched yet. SL_WAIT: again next pass (its own count, 0 at first; it parses in the first
                                   and in the last one) */
int sf_read(const char *path, struct sl_res *r);
int cf_begin(unsigned id);      /* GUI, after a read that was SL_OK: the replacement starts. SL_OK, SL_WAIT or SL_E_* */
int sf_begin(unsigned id);
int cf_frame(void);             /* GUI, each frame after a cf_begin that said SL_WAIT: SL_WAIT, then how it ended, once
                                   (cancelled: SL_E_BUSY) */
int sf_frame(void);
int cf_cancel(void);            /* disk: a project load / Pack / Clean comes next. 1 = not finished, ask again next pass
                                   (it is held meanwhile). Nothing under way: 0 */
int sf_cancel(void);
int cf_waiting(unsigned id);
int sf_waiting(unsigned id);
/* seqfile.c alone. A .seq is read a pattern a pass: sf_read says SL_WAIT in between (it looks at the file and the room
   itself) */
int sf_open(void);              /* GUI, sl_load: may one be loaded now, is there room for the holding patterns. SL_OK / SL_E_* */
void sf_tick(void);             /* GUI, each frame while the first byte of SL_SEQ is not 0 (a load, or its UNDO, on its way) */
int sf_undo(void);              /* GUI, seqclip_b2.c, the grid's UNDO before stock's: 1 = ours (a .seq load goes back), done */
void sf_sent(unsigned q);       /* GUI, stepmod.c sm_mode_b2: sequence q goes to the engine (all 16 in one go: a new project) */

/* clipfile.c, audio task (seqsrc.c seqsrc_tick), once a block while SL_BARS is not 0: the notes due at the next bar */
void cf_tick(const uint8_t *engine, uint8_t *sl);
#define SL_BARS  (SL_CLIP + 0x18u)      /* struct cf's bars: a pad (bit row * 4 + col) waits for the bar */

/* seqfile.c, audio task (ratchet_play.c rt_play_b2): a zero-length player call at step 0 */
void sf_wrap(uint8_t *seq, const void *clock, int32_t a, uint32_t e);

/* ---- saveload_ui.c, GUI task */
void slu_frame(uint8_t *st);    /* from sl_frame: results -> messages, the 5 s, the waiting mark */
void slu_clip_browser(uint8_t *view, unsigned pad);  /* emptypad.c's CLIP, the pad Mode list's LOAD */
void slu_seq_browser(uint8_t *view, unsigned seq);   /* seqclip_b2.c's LOAD */
void slu_save(uint8_t *view, unsigned kind, unsigned id); /* the pad Mode list's SAVE, the roll's SAVE under MIDI */
int slu_kb_done(uint8_t *nv, int ok, unsigned origin);    /* rename.c: the keyboard closed and it was a SAVE's: 1 = taken */

#endif
