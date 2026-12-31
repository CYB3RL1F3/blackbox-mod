/*
 * CYBER2.8: one pad saved as / loaded from a .clip file, one sequence as a .seq file. Flash bank 2 only: without its
 * bank 2 the unit has neither, and stock ignores the two command kinds below.
 *
 *   saveload_ui.c  GUI task   the buttons, the browser with its two filters, the naming keyboard, the messages
 *   saveload.c     GUI, disk  one request at a time: the queue, the Wavetable hand-shake, the names, the file itself
 *   fragxml.c      disk       savexml.c's own writer text (savexml.inc), compiled a second time for bank 2
 *   clipfile.c     GUI, disk  what a .clip holds; the pad's replacement
 *   seqfile.c      GUI, disk, audio   what a .seq holds; the exchange at the loop start; its UNDO
 * 2.10, the whole page as one file, .clipgrp and .seqgrp:
 *   grp_ui.c       GUI task   the Pads view's 4th panel (SAVE, LOAD, UNDO, COLOR)
 *   colmenu.c      GUI task   COLOR's menu (2.11)
 *   clipgrp.c      GUI, disk  what a .clipgrp holds; the 16 pads' replacement
 *   seqgrp.c       GUI, disk, audio   what a .seqgrp holds; the exchange of the 16 sequences at the bar; its UNDO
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
#include "core/j3.h"

#define SL_BTN   0x000u         /* emptypad.c: the Record view's CLIP button (a stock button, 0xa0 bytes) */
#define SL_CORE  0x0a0u         /* saveload.c */
#define SL_UI    0x300u         /* saveload_ui.c */
#define SL_CLIP  0x700u         /* clipfile.c */
#define SL_PASS  0x8fcu         /* ... its last word: passes of the disk task's file command step (wavetable_b2.c file_cmd_b2) */
#define SL_SEQ   0x900u         /* seqfile.c (its big part, the holding patterns, is a permanent block of its own) */
#define SL_UI2   0xb00u         /* saveload_ui.c: the browser's folders */
#define SL_UI3   0xe00u         /* saveload_ui.c: the questions, the groups' last names */
#define SL_CLIPS 0x1000u        /* clipgrp.c */
#define SL_SCRIPT 0x1100u       /* scr_ui.h: the browser on the scripts */
#define SL_SEQS  0x1400u        /* seqgrp.c */
#define SL_UI4   0x1800u        /* saveload_ui.c: the questions' buttons */
#define SL_FX    0x1a00u         /* fxfile.c */
#define SL_BYTES 0x2680u

enum { SL_K_CLIP, SL_K_SEQ,     /* what: a pad (id row << 4 | col), a sequence (id 0x100 | row << 4 | col) */
       SL_K_CLIPS, SL_K_SEQS,   /* the 16 pads (id 0), the 16 sequences (id 0x100): a group */
       SL_K_FX };               /* an FX (id 0x200 | 0..3): .fx1 .. .fx4 */
#define SL_KINDS 5u
#define SL_GRID(kind) ((kind) == SL_K_FX ? 2u : (kind) & 1u)     /* 0 the pads', 1 the sequences': one load at a time on each */
#define SL_GROUP(kind) ((kind) & 2u)
#define SL_PADS(kind) ((kind) == SL_K_CLIP || (kind) == SL_K_CLIPS)     /* what sl_undo takes back */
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
    SL_E_ZONES,                 /* a Multisample with more zones than the project has free. Nothing was touched */
    SL_E_EXISTS,                /* a save that was to ask: the name is taken, nothing was written. name = the file */
    SL_SOME,                    /* a .clipgrp is loaded, WAVs are missing: name = the first one, more = how many others */
    SL_E_NOUNDO                 /* a .clipgrp: the pads it would replace could not be kept for UNDO, more = why (SL_E_ROOM /
                                   _CARD / _FULL). Nothing was touched: the question, then sl_load_over */
};
enum { SL_ASK, SL_KEEP, SL_REPLACE };   /* a save on a name that is taken: SL_E_EXISTS; " 2", " 3" after it; that file
                                           replaced (it is there, whole, until the new one is) */

struct sl_res {
    uint8_t kind, op, status;
    uint8_t undo;               /* a load: 1 it was the Pads page's UNDO (sl_undo); 2 the pads it replaced could not be kept */
    uint16_t id, more;
    char name[256];             /* a save: the file's own name as written ("Bass 2.clip"); SL_E_WAV: the WAV's path; else
                                   the file's, without its folder (of a load that waited: its first 151 characters) */
};

/* ---- saveload.c. GUI task unless it says otherwise */
uint8_t *sl_state(int take);    /* the SL_BYTES block, 0 = none (take: take it now if it can be; 2: from sl_tell only) */
int sl_tell(void);              /* disk, a project load / Pack / Clean has just run: bigproj.c has something to say, bp_frame
                                   runs from the next GUI frame on, until it answers 1. 0: there is no room for the block */
int bp_frame(void);             /* bigproj.c, GUI, from sl_frame */
void *sl_perm(uint32_t bytes);  /* permanent memory, zeroed (a whole number of words) */
unsigned sl_running(void);      /* disk task: stock's file command that runs now, 0: ours does, or none (scr_xml.c) */
int sl_loads(void);             /* a file of ours is read, or waits for its start: what it holds is in no slot yet (2.13) */
int sl_save(unsigned kind, unsigned id, const char *folder, const char *stem, unsigned how); /* the thing as it is now ->
                                   folder\stem.clip / .seq / .clipgrp / .seqgrp, how: SL_ASK .. SL_REPLACE, the folder made
                                   if missing. SL_WAIT: started (the end comes from sl_result), or an SL_E_* at once */
int sl_load(unsigned kind, unsigned id, const char *path);                     /* the same for a load */
int sl_load_over(const char *path);                      /* ... of a .clipgrp after SL_E_NOUNDO: the old pads are not kept */
int sl_undo(void);              /* the Pads page's UNDO: what the last .clip / .clipgrp load replaced comes back, as a load of a
                                   .clipgrp does. SL_WAIT, an SL_E_*, or SL_OK: there is nothing to undo */
int sl_undo_is(void);           /* 1: there is */
void sl_new_project(void);      /* seqfile.c sf_sent: another project's pads and sequences are in place */
int sl_big(void);               /* a project load, Pack or Clean is queued, runs, or its answer waits */
int sl_result(struct sl_res *r);/* 1 = something ended (once each), r = how. Asked every frame: nothing new starts until the
                                   last one is taken */
int sl_busy(void);              /* a save / load is under way (a load that waits for its loop start or bar is not: sl_waiting;
                                   it ends in sl_result like any, and a save / load may start meanwhile, but no second
                                   load on its grid (SL_GRID): SL_E_BUSY) */
int sl_waiting(unsigned kind, unsigned id); /* this pad / sequence has a loaded file (its own or its group's) waiting to
                                   start: kind SL_K_CLIP or SL_K_SEQ */
int sl_look(const char *path, uint32_t *need); /* disk: a file looked through before stock's parser is let at it: SL_OK, or
                                   SL_E_CARD / _BAD / _ROOM. *need: the room the parser takes for the whole of it. Only
                                   for a .clip does saveload.c call it: the other kinds' _read look for themselves */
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
#define SL_TAPS  (SL_CLIP + 0x68u)      /* struct cf's taps: a Clip a load has launched waits for its Launch Quant */
void clip_taps(void);          /* clipfile.c, GUI: once a frame while that is not 0 */
/* seqgrp.c, audio task, the same place, while the word's top bit is set: a .seqgrp waits for the bar */
void sg_bar(const uint8_t *engine, uint8_t *sl);

/* ---- clipgrp.c and seqgrp.c, the groups' own: called by saveload.c as cf_* / sf_* are, the same tasks and rules. id is the
   grid, 0 or 0x100. A snapshot may be too big to copy: it then only checks, and the writing works from the live cells in
   the disk task. Both reads have their own pass count (0 at first) and look at the file and the room themselves */
int cg_snap(unsigned id);
int sg_snap(unsigned id);
void cg_write(void *prn);
void sg_write(void *prn);
void cg_old(void *prn, unsigned pads);  /* disk: the pads of this mask as they are now, with their zones (sl_undo's file) */
int cg_read(const char *path, struct sl_res *r, uint16_t *pass, unsigned pads);   /* pads: those the file must hold */
                                /* SL_OK, or SL_SOME with r's name and more: read, WAVs
                                   missing. Both go on to cg_begin; saveload.c says SL_SOME at the end for an SL_OK there */
int sg_read(const char *path, struct sl_res *r, uint16_t *pass);
int cg_begin(unsigned id);
int sg_begin(unsigned id);
int cg_frame(void);
int sg_frame(void);
int cg_cancel(void);
int sg_cancel(void);
int cg_waiting(unsigned id);    /* id: a pad / a sequence, of the group that is under way */
int sg_waiting(unsigned id);
void cg_late(void);             /* disk, each pass before a command is looked at (sl_fileop) while the first word of
                                   SL_CLIPS is not 0: what the exchange has for it */
int cg_ask(void);               /* 1 = one of the 16 pads is not empty: a load would lose it */
void cg_forget(void);           /* disk, in our command: the page cg_read has read is not wanted */
int sg_open(void);              /* GUI, sl_load: as sf_open */
int sg_undo(void);              /* GUI, the grid's UNDO, before sf_undo and stock's: 1 = ours, done */
void sg_tick(void);             /* GUI, each frame while the first byte of SL_SEQS is not 0 (as sf_tick's) */

/* seqfile.c, audio task (ratchet_play.c rt_play_b2): a zero-length player call at step 0 */
void sf_wrap(uint8_t *seq, const void *clock, int32_t a, uint32_t e);

/* ---- saveload_ui.c, GUI task */
void slu_frame(uint8_t *st);    /* from sl_frame: results -> messages, the 5 s, the waiting mark */
void slu_clip_browser(uint8_t *view, unsigned pad);  /* emptypad.c's CLIP, the pad Mode list's LOAD: .clip */
void slu_seq_browser(uint8_t *view, unsigned seq);   /* seqclip_b2.c's LOADs: both kinds of the grid's files */
void slu_pads_browser(uint8_t *view, unsigned pad);  /* grp_ui.c's LOAD: both kinds of the pads' */
void slu_save(uint8_t *view, unsigned kind, unsigned id); /* the pad Mode list's SAVE, the roll's SAVE under MIDI */
void slu_undo(void);            /* grp_ui.c's UNDO */
void grp_light(void);           /* grp_ui.c: its light */
void slu_grp_save(uint8_t *view, unsigned grid);     /* a page's SAVE: the group's name asked for (SL_GRID) */
void slu_fx_menu(const uint8_t *view);                /* munchi.cpp: FILE in the header of an FX's page: SAVE, LOAD, UNDO */
int slu_fx_asks(void);                                /* ... the menu is up: the knobs under it wait */
void slu_color(uint8_t *view, unsigned id);           /* a page's COLOR: the menu for its selected pad / sequence (as sl_*'s ids) */
int slu_tell(const char *a, const char *b);     /* bigproj.c: a message of its own, two lines. 0: not now, ask again */
int slu_kb_done(uint8_t *nv, int ok, unsigned origin);    /* rename.c: the keyboard closed and it was a SAVE's: 1 = taken */

#endif
