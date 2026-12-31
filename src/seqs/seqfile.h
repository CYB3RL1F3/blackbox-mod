/*
 * What seqfile.c (one sequence, .seq) and seqgrp.c (the 16 of them, .seqgrp) share: stock's addresses, a sequence as the
 * engine and as the app keep it, the reading of a <cell>, the steps of an exchange. Flash bank 2 only; nobody else
 * includes this (saveload.h has what the others call). Original 1010music Blackbox, firmware 3.1.9.
 */
#ifndef SEQFILE_H
#define SEQFILE_H
#include <stdint.h>
#include "files/saveload.h"
#include "stepmod/stepmod.h"

#define FN(addr) ((addr) | 1u)
#define APP      ((uint8_t *)0x24020088u)
#define ENGINE   ((uint8_t *)0x2400a9c0u)
#define ENG      (*(uint8_t *const *)(ENGINE + 0x9a74u))   /* the audio engine; its first words are the clock */
#define ENG_POOL ((uint32_t *)0x240472fcu)                 /* its notes: {events, count, free from | up to, ...} */
#define DISK     ((uint8_t *)0x2401f508u)
#define PERM_LOW (*(volatile uint32_t *)0x2400008cu)
#define HEAP_TOP (*(volatile uint32_t *)0x24000088u)
#define BLOCKS   (*(volatile uint32_t *)0x2400a58cu)       /* + 1 every audio block */
#define WDG      ((void *)0x2400a584u)
#define SEQMODE_TAG (*(volatile uint32_t *)0x388006f4u)    /* seqmode.c S->tag, backup SRAM */
#define RCC_AHB4ENR (*(volatile uint32_t *)0x580244e0u)
#define BKPRAMEN (1u << 28)
#define DMB() __asm__ volatile("dmb" ::: "memory")

#define REF_VT   0x080eaf38u
#define TAG      0x080cfba4u
#define STORE_VT 0x080eeaa8u
#define APP_UNDO (APP + 0xe868u)          /* 4 stores, the cell's id at + 0xb4 (0xe91c) */
#define UNDO_ID  (*(uint16_t *)(APP + 0xe91cu))
#define UI_POOL  (APP + 0xe978u)          /* the notes of UNDO, of the clipboards and of a .seq's sets */
#define APP_POOL ((const uint32_t *)(APP + 0x1840u + 0x723cu))   /* the cells' notes */
#define NOTE_IDS (APP + 0xe808u)
#define APP_REC 0x8cc1u                /* REC is on */
#define APP_SEQ 0x1cu                  /* u16: the sequence chosen, REC's */
#define APP_CHANGED 0x8cc4u
#define APP_SONG_IN 0xeaa0u            /* GUI frames until stock works out how long the song's sections are (the longest pattern each calls):
                                          10 from a hand's Step Count or Step Len on (0x0809fe54), then FUN_0809c2c8 */
#define SONG_LATER() (*(volatile uint32_t *)(void *)(APP + APP_SONG_IN) = 10u)
#define LAYER    0x2cu
#define POOL_MAX 0x4000u

typedef struct { uint32_t w[6]; } event_t;                /* stock's note: type, start, length, id, value, value 2 */

#define fw_get        ((uint32_t (*)(const void *, unsigned))FN(0x08093e9c))
#define fw_set        ((void (*)(void *, unsigned, uint32_t))FN(0x08093ecc))
#define fw_ev_get     ((int (*)(const void *, uint32_t, event_t *))FN(0x08063d08))
#define fw_ev_insert  ((void (*)(void *, const event_t *))FN(0x08063938))   /* by its start; no look for its id */
#define fw_list_clear ((void (*)(void *))FN(0x08063cc0))
#define fw_pool_init  ((void (*)(void *))FN(0x08063ab4))
#define fw_renum      ((void (*)(void *, void *, int))FN(0x08063c58))
#define fw_cell       ((uint8_t *(*)(uint8_t *, const void *, unsigned))FN(0x08097ce8))
#define fw_gui_post   ((void (*)(void *, const void *))FN(0x080b5758))
#define fw_param      ((void (*)(uint8_t *, uint32_t, uint32_t, uint32_t, uint32_t, unsigned))FN(0x0804c59c))
#define fw_ev_set     ((void (*)(uint8_t *, uint32_t, const event_t *, uint32_t, unsigned))FN(0x0804c798))
#define fw_ev_del     ((void (*)(uint8_t *, uint32_t, uint32_t, unsigned))FN(0x0804c7e8))   /* id 0: all of them */
#define fw_mods_send  ((void (*)(uint8_t *, const void *))FN(0x0809a538))
#define fw_message    ((void (*)(uint8_t *, const void *))FN(0x08051738))
#define fw_halloc     ((void *(*)(uint32_t))FN(0x08044404))
#define fw_hfree      ((void (*)(void *))FN(0x08044470))
#define fw_crit_in    ((void (*)(void))0x08087fd9u)        /* vPortEnterCritical, vPortExitCritical */
#define fw_crit_out   ((void (*)(void))0x08088025u)
#define fw_wdg        ((void (*)(void *))FN(0x080469c4))
#define fw_div        ((int64_t (*)(int64_t, int64_t))FN(0x080c8494))
/* the audio side */
#define fw_release    ((void (*)(uint8_t *, int32_t, uint32_t, int))FN(0x0805d56c))   /* every note that sounds ends */
#define fw_keys_off   ((void (*)(uint8_t *, uint32_t))FN(0x0805e0f8))                 /* and every key held on it */
#define fw_pat_stop   ((void (*)(uint8_t *, int32_t, uint32_t))FN(0x0805c148))        /* "the pattern + 0xc20 stops", */
#define fw_pat_start  ((void (*)(uint8_t *, int32_t, uint32_t))FN(0x0805c330))        /* "starts": a pattern change's */
#define fw_to_app     ((void (*)(uint32_t, const void *))FN(0x0804f504))
#define fw_mods_zero  ((void (*)(void *))FN(0x0806fb10))
#define fw_mod_bind   ((void (*)(uint8_t *, const void *))FN(0x080519e0))             /* the engine's message 0x3a */
#define fw_mod_now    ((float (*)(void *))FN(0x0806fb30))                             /* what the slots add */
#define fw_step_ticks ((int64_t *(*)(int64_t *, uint8_t *))FN(0x0805cac0))
#define fw_now_ticks  ((void (*)(int64_t *, const void *, int32_t))FN(0x08069c44))    /* of sample + n, no Groove */
#define fw_tick_pos   ((void (*)(int64_t *, const void *, const int64_t *))FN(0x08069e84))
#define fw_raw_pos    ((void (*)(int64_t *, const void *, const int64_t *))FN(0x0804d798))
/* the file */
#define fw_f_open     ((int (*)(void *, const char *, int))FN(0x08086534))
#define fw_f_read     ((int (*)(void *, void *, uint32_t, uint32_t *))FN(0x08086866))
#define fw_f_lseek    ((int (*)(void *, uint64_t))FN(0x08086d96))
#define fw_f_close    ((int (*)(void *))FN(0x08086d76))
#define fw_doc        ((void (*)(void *, int, int))FN(0x0804ac6c))
#define fw_doc_parse  ((int (*)(void *, const char *, uint32_t))FN(0x0804b018))
#define fw_doc_end    ((void (*)(void *))FN(0x080499d0))
#define fw_child      ((void *(*)(void *, const char *))FN(0x08049ea4))
#define fw_attr       ((void *(*)(void *, const char *))FN(0x0804a4c4))
#define fw_attr_int   ((int (*)(void *, int *))FN(0x0804a03c))
#define fw_attr_str   ((const char *(*)(void *, const char *, int))FN(0x0804a66c))
#define fw_cell_read  ((void (*)(void *, void *))FN(0x08095bfc))
#define fw_cell_reset ((void (*)(void *, const uint8_t *))FN(0x08094a1c))
#define FIL_BYTES 0x58u
#define FIL_SIZE(f) ((const uint32_t *)((const uint8_t *)(f) + 0x10))
#define STR(a) ((const char *)(a))
#define S_CELL   STR(0x080cf204)
#define S_ROW    STR(0x080cf11c)
#define S_COLUMN STR(0x080cf120)
#define S_LAYER  STR(0x080cf128)
#define S_SEQSUB STR(0x080cf130)
#define S_TYPE   STR(0x080cc1b0)

/* the engine's queues, GUI task -> audio task: 64 places each; a post past 32 waiting ones waits a millisecond */
#define Q_PARAM_RD (*(volatile uint32_t *)(ENG + 0xdde0u))
#define Q_PARAM_WR (*(volatile uint32_t *)(ENG + 0xdde4u))
#define Q_EV_RD    (*(volatile uint32_t *)(ENG + 0xe9e8u))
#define Q_EV_WR    (*(volatile uint32_t *)(ENG + 0xe9ecu))
#define Q_ROOM     0x20u
#define Q_APP      0x15238u               /* e + this: the engine's queue to the app */

/* the engine's sequence object */
#define SEQ_ID     0x18
#define SEQ_STEP   0x20
#define SEQ_NEXT   0x28                   /* int64: the next step's sample */
#define SEQ_RUNS   0x30
#define SEQ_MUTED  0x41
#define SEQ_MIDI   0x44
#define SEQ_KEYSOUT 0x50
#define SEQ_ON     0x58
#define SEQ_PADS   0x59
#define SEQ_STEPMODE 0x5e
#define SEQ_NEWMODE 0x5f
#define SEQ_SONG   0x60
#define SEQ_CHAN   0x69
#define SEQ_VOICES 0x270                  /* its notes that sound */
#define SEQ_M_COUNT 0x278
#define SEQ_M_LEN  0x2ac
#define SEQ_M_X    0x2e0
#define SEQ_PATS   0x320
#define SEQ_PAT    0xc20
#define SEQ_NEXTPAT 0xc24
#define SEQ_HELD   0xc28                  /* a byte a note, 0..126: the keys held on it */
#define SEQ_QUIET  0xca7                  /* its pattern changes are not told (stock's own flag) */
#define SEQ_KEYS   0xca9
#define SEQ_PAD    0xcac
#define SEQ_QUANT  0xcb0                  /* int64, ticks */

struct pat {
    uint32_t len, count;
    float gate;
    uint32_t list[5];                     /* handles, count, play index, flag, pool */
    uint32_t scene, sub[3];
    int64_t at, base;                     /* a change to it: its sample; the loop's start, ticks */
    uint16_t num, _r[3];
};
_Static_assert(sizeof(struct pat) == 0x48, "a pattern state");
#define PATS(seq) ((struct pat *)((seq) + SEQ_PATS))
#define PLAYING(seq) (*(struct pat *volatile *)((seq) + SEQ_PAT))

#define P_LEN    0x85u
#define P_COUNT  0x86u
#define P_DUTY   0x49u
#define P_QUANT  0x46u
#define P_MODE   STEPMOD_PARAM            /* 0xb7 */
#define P_PAD    0xb9u
#define P_PLAYS  0xbeu
#define P_ACTIVE 0xc0u
#define P_OUT    0x6bu
#define P_CHAN   0x7au
#define P_STEPMODE 0x88u
#define P_KEYS   0xb8u
#define P_GROOVE 0x145u
#define P_EUCLID 0x195u
#define MIDI_MODE 2u

#define MODS     12u                      /* a pattern's CC records, at most */
#define NOTES    511u                     /* ... and its notes */
struct mod { uint32_t amount; uint16_t src, dest, slot, _r; };
_Static_assert(sizeof(struct mod) == 12, "a CC record");
#define ROOM_LEFT 0x10000u                /* left free after a permanent take, as saveload.c and seqclip_b2.c leave it */

struct seqset {                           /* a sequence's settings as the engine takes them */
    uint8_t mode, act, pad, out, chan, stepmode;
    int64_t quant;
};

struct ref { uint32_t vt; uint16_t id, _r; };
struct msg { uint16_t id, _r0; uint32_t tag; uint16_t cell, _r1; uint32_t a, b, c; };

/* what UNDO holds: a word nothing reads there and every copy into it clears (FUN_08063cc0) */
#define MARK_OURS 0x5e910001u             /* seqfile.c: the sequence our last .seq took the place of */
#define MARK_WAIT 0x5e910002u             /* ... nothing newer than the .seq that waits */
#define MARK_GRID 0x5e910003u             /* seqgrp.c: the grid the last .seqgrp took the place of */
#define MARK_GRID_WAIT 0x5e910004u        /* ... nothing newer than the .seqgrp that waits */
#define MARK_GONE 0x5e910005u             /* ... that grid is no longer kept, and what stock's copy holds is older */
#define MARK_NONE 0x5e910006u             /* ... nothing of this project: UNDO does nothing (seqclip_b2.c) */
#define UNDO_MARK (((uint32_t *)(APP_UNDO + 0x18u))[2])

/* ---- stores */
static inline uint32_t *list_of(void *store) { return (uint32_t *)((uint8_t *)store + 0x18); }
static inline uint32_t notes_of(const void *store) { return *(const uint32_t *)((const uint8_t *)store + 0x1c); }
static inline struct mod *mods(const uint8_t *store) { return *(struct mod *const *)(store + 0x10); }
static inline uint16_t *mods_n(uint8_t *store) { return (uint16_t *)(store + 0x14); }
uint8_t *sf_cell(unsigned id, unsigned l);                /* the app's cell */
void sf_copy_settings(uint8_t *to, const uint8_t *from);
void sf_copy(uint8_t *to, const uint8_t *from);           /* settings and notes */
uint32_t sf_copy_mods(struct mod *to, const struct mod *from, uint32_t n);
void sf_copy_all(uint8_t *to, uint8_t *from);             /* and the CC records */

/* ---- the file, disk task */
struct piece { uint32_t off, size, lt, eq, ev; };         /* a <cell>: its place, what its parser will need, its notes */
struct scan {                                             /* zeroed at first */
    uint32_t at, lt, eq, ev, start, k, nn, last, open, quote;
    int32_t depth;
    uint8_t in, tag, ends, name[8];
};
int sf_scan(struct scan *s, struct piece *p, unsigned max, const uint8_t *buf, uint32_t n); /* SL_OK or SL_E_BAD */
void sf_block_empty(uint8_t *block);                      /* the load block's sequences */
#define BLOCK_SEQ(block, row, col) ((block) + 0x3c0u + (row) * 0x370u + (col) * 0xb0u)
/* a <cell> -> its sequence of the load block: (0,0) and its bit in seen[0], or, grid, where it says, seen[row * 4 + col] */
int sf_read_cell(const char *path, const struct piece *p, uint8_t *block, uint8_t *seen, int grid);

/* ---- the engine's side. GUI task unless it says otherwise */
uint8_t *sf_engine(unsigned id);
static inline int is_midi(const struct seqset *s) { return s->mode == MIDI_MODE; }
void sf_settings(struct seqset *s, const uint8_t *l0);
int sf_engine_has(const struct seqset *s, const uint8_t *q);
void sf_post_settings(uint32_t eng_id, const uint8_t *l0);
#define SETTINGS_ROOM (Q_ROOM - 20u)
void sf_by_cc(const uint8_t *l0, uint8_t *s);
void sf_unbind(uint32_t eng_id);
void sf_compare(uint8_t *seq, unsigned id, struct seqset *s);
/* either task, the audio task or a critical section */
void sf_tick_pos(int64_t *out, uint8_t *clock, int64_t t);  /* ticks -> samples, through the Groove */
unsigned sf_swap(uint8_t *seq, unsigned act);             /* the pattern states 0..3 <-> 4..7 -> the pattern that played */
void sf_put(uint8_t *seq, const struct seqset *s);
void sf_bind(uint8_t *store, uint8_t *seq);
void sf_keys_off(uint8_t *seq, uint32_t e);
void sf_next_step(uint8_t *seq, uint8_t *clock, int64_t pos);

/* each other's */
int sf_stands(void);                                      /* GUI: a .seq (or its UNDO) is on its way */
#define SF_ALL ((uint8_t *)4u)                            /* struct sf's arm: the 16 of a .seqgrp, this block (sg_wrap) */
void sf_arm_all(uint8_t *sl, int on);                     /* audio */
void sg_wrap(uint8_t *seq, const void *clock, int32_t a, uint32_t e);
int sg_stands(void);                                      /* GUI: a .seqgrp (or its UNDO) is on its way */
void sg_forget(void);                                     /* GUI: the grid UNDO keeps goes (its pattern states are needed) */
void sg_sent(unsigned q);                                 /* GUI: as sf_sent */
void rt_drop(uint8_t *seq);                               /* ratchet_play.c: its pending hits */
void sm_mode_b2(const uint8_t *store, uint32_t mode);     /* stepmod.c */
uint8_t *j3_block_b2(void);

#endif
