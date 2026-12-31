/*
 * SCRIPT (2.13), the project's side: which scripts it uses, their loading, their values. The language is script.h.
 *  - scr_load.c .. the table of the project's scripts, their files, memory, errors (GUI and disk tasks; scr_load.h)
 *  - scr_xml.c, scr_pack.c   their names in preset.xml, a .clip ..; Pack's and Save As's copies of them
 *  - scr_eng.c ..  the clock, the sound, the curves, the values the settings read (audio and disk tasks; scr_eng.h)
 * Bank 2 only: without BBEXTRA.BIN SCRIPT is in no list and none of this runs. Nothing is taken before the first script
 * is chosen or a project that has one is opened; with none in use not one instruction runs in an audio block (PF_GATE's
 * PF_SCR).
 *
 * A script of the project has a number, 0 .. SCR_MAX - 1: a slot's source is SCR_SRC + number, in preset.xml
 * src="js:\Scripts\strange-lfo.ts". Two slots with the same file share the number. It stays that file's when no slot
 * names it any more, until another file needs it: a clipboard and UNDO hold numbers.
 */
#ifndef SCR_H
#define SCR_H
#include <stdint.h>
#include "scripts/script.h"

#include "core/j3.h"

#define SCR_MAX 16u                /* different scripts a project */
#define SCR_SRC 0x1100u            /* the source codes: between the pads' envelopes (0x1000 ..) and LIVE REC (0x2000) */
#define SCR_IS_SRC(c) ((uint32_t)(c) - SCR_SRC < SCR_MAX)
#define SCR_NUM(c) ((c) - SCR_SRC)
#define SCR_SRC_NONE (SCR_SRC + SCR_MAX)   /* SCRIPT is chosen, no file yet: no script's, its slot moves nothing. In
                                              preset.xml src="js:" */
#define SCR_IS_LISTED(c) ((uint32_t)(c) - SCR_SRC <= SCR_MAX)      /* either: the Source list says SCRIPT */
#define PF_SCR 0x80u               /* PF_GATE's last bit: a slot follows a script */

enum { SCR_NONE, SCR_WAIT, SCR_LOADING, SCR_READY, SCR_ERROR };

/* ---- scr_load.c: GUI task ---- */

/* The number of this file ("\Scripts\lfo.ts"). Its loading is asked for if it is new here or had an error. Chosen by
   the GUI while it plays (SCR_READY) it is read again, its file may be another one now: it plays on until that is
   ready, or an error. -1: 16 are in use, there is no memory, or the path is over 127 characters. The disk task may ask
   too, while it reads a project, a .clip, a .seq: the number is kept until a slot has it */
int scr_use(const char *path);

/* SCR_NONE .. SCR_ERROR. A load past 5 s is an error, whatever the card does */
unsigned scr_state(unsigned n);

/* Its file, kept while a slot names it, whether it is there or not; "" */
const char *scr_path(unsigned n);

/* The file's name alone, no folder and no ending: the Script row; "" */
const char *scr_name(unsigned n);

/* A path's last part, the file's name with its ending */
const char *scr_file_name(const char *path);

/* One line, 52 characters at most: "shapes.ts line 12: unknown name spede"; "". A script that is SCR_READY has one
   while there is no memory for it on one more pad: it plays where it did */
const char *scr_error(unsigned n);

/* A script whose error has not been shown yet: its number, once an error; -1 */
int scr_told(void);

/* BACK, another file, another project: what comes late is thrown away */
void scr_cancel(unsigned n);

/* Bit n: a slot still names script n. The others are let go, their memory given back; one that comes back (a paste,
   UNDO) is read again. Nothing is let go while a project's load is on its way or a .clip, .seq .. is read: ask again
   once the slots are there. Asked the same again it does nothing: it may be asked in each frame */
void scr_keep(uint32_t used);

/* ---- scr_xml.c: a slot's script in the files ---- */

/* The src of a source that SCR_IS_LISTED, in a project's preset.xml (seqpage.c sx_src_name_b2): "js:" and the file;
   "js:.\Scripts\lfo.ts" where it lies in the project's own folder. Good until the next call */
const char *scr_xml_name(unsigned code);

/* .. in a .clip, .seq, .fx1 .. (savexml.inc): the whole path always */
const char *scr_xml_whole(unsigned code);

/* .. and back (sx_src_code_b2). 0: there is no number for it, the slot is left out, and scr_frame tells it */
uint32_t scr_xml_code(const char *name);

/* GUI task, once a frame, after scr_slots: what the loader has to say */
void scr_frame(void);

/* ---- what holds slots beside the project (seqfile.c, seqgrp.c, fxfile.c: UNDO) ----
   This source's number goes to another file: a slot that has it goes. scr_drop_slots does it in a list of slots -> how
   many stay */
void sf_drop_source(unsigned code);
void sg_drop_source(unsigned code);
void fx_drop_source(unsigned code);
unsigned scr_drop_slots(void *slots, unsigned count, unsigned code);

/* ---- scr_load.c: disk task, on each of its passes ---- */

/* Only once there is a block (scr_block). It calls scr_ahead. 1: a file command waits, because a script is being read
   (the heap is in use) or its memory is on its way back */
int scr_disk(void);

/* The permanent memory that the next scr_use takes: 0 once the block is there (bigproj.c) */
uint32_t scr_takes(void);

/* ---- the hand-over ----
   THE BLOCK. scr_load.c takes it from permanent memory (zeroed) before the first script has a number, once, and never
   gives it back. Its address is the word J3_SCR of the J3 block, 0 until then. Its first SCR_ENG_BYTES are the
   engine's (scr_eng.h; all 0 to begin with), then struct scr_ready, the rest is scr_load.c's.

   A PROGRAM, its instances and its curve have memory of their own. The disk task alone (scr_disk) writes it, gives it
   back or uses it again, and only once scr_ready.prog[n] is 0: the audio task looks there anew in every block and keeps
   nothing of it, and the curves are made in the disk task too, so nobody is left who could still read them.
     to begin    the program, its instances and its curve's room are there -> scr_begins(n, p, room) -> prog[n] is p.
                 An instance may come later
     to end      prog[n] is 0 -> (disk task) the memory is free. A stopped script (scr_stopped) ends too */
#define J3_SCR (J3_SEQX - 8u)              /* (a free word of the J3 block, 0 at boot) */
#define SCR_ENG_BYTES 0x8580u
#define SCR_ALL 16u                        /* no pad: an FX, a macro */
#define SCR_CURVE_BYTES 4616u              /* the room of a curve: on a whole 8, noise or not */

/* what is ready, at the block + SCR_ENG_BYTES. prog[n] is written last when a script begins, and 0 before anything of
   it is given back; inst[n][q] (q: a pad, or SCR_ALL for a script that hears no pad) once sc_init has ended well */
struct scr_ready {
    const struct sc_prog *volatile prog[SCR_MAX];
    struct sc_inst *volatile inst[SCR_MAX][SCR_ALL + 1u];
    volatile uint32_t packs;               /* Pack goes on after its command: scr_packs */
};

/* it is made ahead, and takes a curve's room */
static inline __attribute__((always_inline)) int scr_curved(const struct sc_prog *p)
{
    return sc_ahead(p) && !sc_light(p);
}

static inline __attribute__((always_inline)) uint8_t *scr_block(const uint8_t *j)
{
    return *(uint8_t *const volatile *)(j + J3_SCR);
}

/* Pack still needs the project it has read (scr_pack.c): nobody else may have its place yet (saveload.c) */
static inline __attribute__((always_inline)) int scr_packs(const uint8_t *j)
{
    const uint8_t *block = scr_block(j);
    return block && ((const struct scr_ready *)(const void *)(block + SCR_ENG_BYTES))->packs;
}

/* ---- scr_load.c, for the engine ---- */

/* Audio or disk task: a call ended in an error (a run's, script.h). The rest is done later, in scr_disk */
void scr_stopped(unsigned n, const struct sc_inst *in, int result);

/* ---- the engine, for scr_load.c: disk task ---- */

/* Before prog[n] is p: nothing of an earlier program n is left. room: SCR_CURVE_BYTES where scr_curved(p), else 0 */
void scr_begins(unsigned n, const struct sc_prog *p, void *room);

/* The instances that script n takes now, a bit each: pad q, 1 << SCR_ALL. It may change at any time (a slot more, a
   slot less): looked at in scr_disk while the script is there. An instance that is left out may go after this answer,
   not before: the answer is what makes the audio task stop calling it */
uint32_t scr_insts(unsigned n, const struct sc_prog *p);

/* The last thing of each pass: a piece of the curves that are made ahead, at most 0.5 ms */
void scr_ahead(void);

/* ---- the engine, for the settings ---- */

/* Any task: where a slot of `pad` (one of its sends too; SCR_ALL: an FX, a macro) reads this source. The address never
   moves; the value is 0 while the script loads and after an error, and is worked out from this call on, until scr_slots
   finds no such slot. Where no script was ever chosen it is a place that holds 0 for good */
const float *scr_value(unsigned code, unsigned pad);
#define SCR_SOURCE(value) ((const void *)((value) - 1))    /* as one of stock's sources, which are read at + 4 */

/* GUI task, once a frame from the first slot on (wavetable_b2.c): which scripts the slots of the pads, the sequences
   and the FX name -> scr_keep, PF_SCR. So a load, UNDO, a paste or Clear needs no call of its own */
void scr_slots(void);

/* ---- the engine: audio task ---- */

/* Once a block with PF_SCR, before the macros and before every setting that reads (seqsrc.c). 1: the next one too */
int scr_tick(const uint8_t *engine, uint8_t *j);

/* The mix of the pad with these insert settings, before its insert: only if a script hears it (insert_dsp.c, insert.h
   SCR_FADE). r 0: one channel */
struct ins_set;
void scr_tap(const struct ins_set *set, const float *l, const float *r, int frames);
#endif
