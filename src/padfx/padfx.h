/* The pad's own filter and delay (2.9; 2.10: the delay's Mode, its Time in ms): their nine settings as modulation targets.
   padfx.c: what they are, where the engine reads them. The page is page2.c, the sound padfx_dsp.c. */
#ifndef PADFX_H
#define PADFX_H
#include <stdint.h>
#include "core/j3.h"
#include "grain/grain.h"
#include "padfx/pad_mod.h"
#include "padfx/padfx_dsp.h"
#include "rev/revmod.h"
#include "stretch/txmod.h"

/* PF_MODE the filter's Mode, PF_DMODE the delay's. PF_TIME and PF_SYNC share a knob: the one the delay's Mode uses is on it
   (page2.c; Off: Time); each keeps its value and its slots while the other is used */
enum { PF_CUT, PF_RES, PF_MODE, PF_FILT, PF_SYNC, PF_FB, PF_SEND, PF_DMODE, PF_TIME, PF_N };
enum { FILT_OFF, FILT_ON, FILT_DELAY };    /* off; on the pad's whole sound; in the delay's loop */
enum { DM_OFF, DM_NORMAL, DM_SYNCED, DM_PINGPONG, DM_PPSYNC };    /* the delay's Modes. Off: nothing goes in, as with Send at 0 */
#define DM_SYNC 1u                         /* dm_bits: its time is Sync's; it is Ping-Pong */
#define DM_PING 2u
static inline __attribute__((always_inline)) unsigned dm_bits(unsigned mode) { return mode ? mode - 1u : 0u; }
/* No nine ids in a row are free (500 in the registry): four, three, two apart. None is compared with anything by stock */
static const uint16_t pf_ids[PF_N] = {0x0eb, 0x0ec, 0x0ed, 0x0ee, 0x182, 0x183, 0x194, 0x17d, 0x184};
#define TIME_TOP 535                       /* Time: a place in padfx.c's list, 5 .. 4000 ms (pf_ms); 235: 500 ms */
static const int16_t pf_def[PF_N] = {1000, 500, 0, 0, 8, 400, 0, DM_OFF, 235};   /* Cutoff open; Mode Off or Send 0: no delay */
static const int16_t pf_top[PF_N] = {1000, 1000, 3, 2, 16, 1000, 1000, DM_PPSYNC, TIME_TOP};   /* the highest of each; the lowest is 0 */
/* the settings that are one of a list's names, whatever moves them. The others - Time too - go between their steps: val[]
   0..1 is the lowest to the highest */
#define PF_LISTS (1u << PF_MODE | 1u << PF_FILT | 1u << PF_SYNC | 1u << PF_DMODE)
/* the delay's five. A store with one of them, or with a slot on one, has its Mode too (pf_ensure, read_pad), so the file says
   it, Off as well: a file that has some of them and no Mode is an older one, whose delay is on (eqx.c pf_load) */
#define PF_DELAY (1u << PF_SYNC | 1u << PF_FB | 1u << PF_SEND | 1u << PF_DMODE | 1u << PF_TIME)
extern const char *const pf_xml[PF_N];     /* their names in a project's file */
/* 2.9 had two of them otherwise, under these names: the Ping-Pong switch (0, 1) and Sync, a list of ten (eqx.c pf_load); a
   test build of 2.10 the Mode, without Off (0 Normal .. 3 PP Sync, Sync when it was not said). Unused places of the registry
   hold the names, for the slots of such a file, with the ids of the settings now */
#define PF_OLD_PING "pdpingpong"
#define PF_OLD_SYNC "pdsync"
#define PF_OLD_MODE "pdmode"
#define PF_OLD_PING_AT 0x10bu
#define PF_OLD_SYNC_AT 0x10cu
#define PF_OLD_MODE_AT 0x19cu
static inline __attribute__((always_inline)) int pf_index(unsigned id)
{
    if (id - 0x0ebu < 4u)
        return (int)(id - 0x0ebu);
    if (id - 0x182u < 3u)
        return id == 0x184u ? PF_TIME : (int)(id - 0x182u + PF_SYNC);
    return id == 0x194u ? PF_SEND : id == 0x17du ? PF_DMODE : -1;
}

/* Time's list, in ms: 5 .. 100 by 1, 300 by 2, 1000 by 5, 2000 by 10, 4000 by 20; x: a place, or between two */
static inline __attribute__((always_inline)) float pf_ms(float x)
{
    return x < 95.0f ? 5.0f + x : x < 195.0f ? 100.0f + 2.0f * (x - 95.0f) : x < 335.0f ? 300.0f + 5.0f * (x - 195.0f)
         : x < 435.0f ? 1000.0f + 10.0f * (x - 335.0f) : 2000.0f + 20.0f * (x - 435.0f);
}

/* does sound go into the delay, or could it: its Mode not Off and its Send over 0, each by its value or by a slot (mods) */
static inline __attribute__((always_inline)) int pf_sends(const float *v, unsigned mods)
{
    return (v[PF_DMODE] > 0.0f || (mods >> PF_DMODE & 1u)) && (v[PF_SEND] > 0.0f || (mods >> PF_SEND & 1u));
}
struct pf_pad {
    float val[PF_N];                           /* what the DSP reads: 0..1 (Time: its list's end to end), a list's index */
    struct pf_src base[PF_N], lat[4];          /* the knobs; VEL, KEY, LFO 1, ENV of the pad's newest note */
    struct pf_par par[PF_N];
    struct pf_mail mail[12];                   /* the GUI's list of slots, taken by the audio task when req has the pad */
    uint8_t nmail;                             /* (PF_BUSY: the GUI is writing the list) */
    uint8_t need;                              /* the lat[] the slots read, NEED_B */
    uint16_t mods;                             /* the settings with a source */
    uint32_t lfos;                             /* LFO 2 / 3: read by a slot */
    uint32_t sig;                              /* the slots as last read (GUI) */
    uint32_t last;                             /* the newest note's number */
    uint32_t seqs;                             /* audio: the slots with a MOD SEQ state of seqsrc.c's, bit k x 3 + slot */
};
struct pf_seen { uint32_t word, what; };       /* GUI: a pad's store as last looked at: its type and count, its content */
struct pf {
    uint16_t used, modp;                       /* pads in use: Filter On, a delay that is fed, or a slot that can do either; with a slot bound */
    uint16_t req;                              /* GUI: pads whose mail is new */
    uint16_t drop;                             /* GUI, disk (atomic or): pads whose repeats must go; the audio task takes it */
    uint16_t full;                             /* audio: pads whose new sound is being left out, the delays' memory full */
    uint16_t marked;                           /* GUI: pads whose store holds the mark (padfx.c look) */
    struct pf_pad p[16];
    struct pf_seen seen[16];
    struct pfx_bank snd;                       /* the sound's own: audio task (padfx_dsp.h) */
    /* nothing in use (padfx.c, NOT IN USE), the GUI's: */
    uint16_t held, bound;                      /* pads with a setting or a slot of ours; with one on Filter, Send or the delay's Mode ccabs.c moves
                                                  the knob for, today: the GUI stays awake for those */
    uint16_t soon;                             /* pads one of ours was put in lately (atomic or: any task) */
    uint8_t asked;                             /* pf_ask came (any task writes 1) */
    uint8_t calm;                              /* frames without a pad in use */
    uint32_t slept;                            /* the GUI slept: `look` first */
    uint16_t *head[16];                        /* where pf_stirs looks: the two unused bytes of each pad's first setting */
    uint8_t shown;                             /* the pad one of whose nine settings, or Main+, is on screen (16: none) */
    /* pads with slots bound that are not in use, the audio task's (padfx.c quiet) */
    uint8_t at[16];                            /* where LFO 2's Wave was in the pad's list (the other seven behind it) */
    uint16_t dirty;                            /* pads whose val[], sources or marks others wrote: pfx_tick looks at them (atomic or: any task) */
    uint16_t rests;                            /* which they are */
    uint16_t late;                             /* LFO 1 or ENV is read: latched while a note sounds */
    uint32_t lfos;                             /* LFO 2 / 3 are read (bit pad x 2 + k): they run on */
    uint32_t seqs;                             /* seqsrc.c's states nobody reads now (MOD SEQ, no Glide): theirs still, not followed */
    struct rv rv;                              /* 2.11: the slots on Reverse (revmod.h) */
    uint32_t lent;                             /* 2.12: rv.lfos | gr.lfos | tx.lfos (lfos_whose reads one word, as in 2.11). After rv, which stays where it was:
                                                  a note's start on such a pad costs what it did */
    struct gr gr;                              /* 2.12: a Granular pad's grain settings (grain.h) */
    struct txm tx;                             /* 2.12: the slots on Texture's Grain Size and Scatter (txmod.h) */
};
/* The word at J3_PF: 0 nothing of 2.9 was used; 1 the state is asked for (pf_ask); 2 only the pad view's second pages were
   (page2.c), no state; else the state's address, + PF_DOZE while the GUI sleeps. A frame with 0 there calls nothing of 2.9's
   (wavetable_b2.c wt_poll_b2) */
#define PF_ASKED 1u
#define PF_PAGES 2u
#define PF_DOZE  1u
static inline __attribute__((always_inline)) struct pf *pf_state(const uint8_t *j)
{
    uint32_t f = *(const uint32_t *)(j + J3_PF);
    return f > PF_PAGES ? (struct pf *)(f & ~PF_DOZE) : 0;
}
/* THE GATE, the byte after LIVE REC's (liverec_eng.c LR_GATE; seqsrc_tick reads the two in one load): not 0 while the audio
   task has something to do here. Set by the GUI after what it is for, cleared by the audio task (which no GUI code can come
   in the middle of) once this says there is nothing: no pad in use, no slot to bind or let go, nothing that still sounds.
   PF_WATCH: that, but a slot that waits has a source which runs by itself (pdfx_quiet).
   PF_REV, a bit beside them: a pad has a slot on Reverse, or had one until now (revmod.c rv_block).
   PF_MAC, another: a macro moves (macro.c mac_tick). A further bit (16, 32 ..) goes the same way: seqsrc.c tick_mac */
#define PF_GATE(j) (*(volatile uint8_t *)((j) + J3_FXS + 15u))
#define PF_WATCH 2u
#define PF_REV 4u
#define PF_MAC 8u
#define PF_GRN 16u                         /* 2.12: a pad's grains are ours, or were until now (grain.c gr_block) */
#define PF_SPD 32u                /* a Clip has a Speed, or a pad is on Stretch's Texture (clipspd.h) */
#define PF_TXM 64u                /* .. with a slot on its Grain Size or its Scatter, or had one until now (txmod.c) */
/* GUI: opened for the nine settings (1: PF_WATCH goes), for Reverse (PF_REV), a macro (PF_MAC). The audio task may write it in
   between: not over that */
static inline __attribute__((always_inline)) void pf_open(uint8_t *j, unsigned bit)
{
    uint8_t *g = j + J3_FXS + 15u, was = *(volatile uint8_t *)g;
    while (!__atomic_compare_exchange_n(g, &was, (uint8_t)(bit != 1u ? was | bit : (was & ~PF_WATCH) | 1u), 0,
                                        __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST))
        ;
}
/* a slot on this setting is this part's, not stock's: one of the nine, Reverse, one of a Granular pad's twelve (grain.h), or one of
   Texture's two (txmod.h) */
static inline __attribute__((always_inline)) int pf_ours(unsigned id)
{
    return pf_index(id) >= 0 || id == P_REVERSE || gr_index(id) >= 0 || txm_index(id) >= 0;
}
static inline __attribute__((always_inline)) int pf_idle(const struct pf *f)
{
    typedef uint32_t __attribute__((may_alias)) word;                          /* (req and drop) */
    return !(*(const volatile uint16_t *)&f->used | *(const volatile word *)&f->req | *(const volatile uint16_t *)&f->full |
             *(const volatile uint32_t *)&f->snd.have);
}
void pf_register(void *table);
void pf_ensure(uint8_t *store, unsigned id);
void pf_touch(uint8_t *store);                 /* it holds something of ours, or will at once */
void pf_ask(void);
int pf_stirs(uint32_t word);                   /* asleep: 1 = a pad may have something of ours now (word: J3_PF's) */
int pf_moved(uint32_t word);                   /* ... or lost slots that wait there */
int pf_shown(void);                            /* a pad's Main (Main+, with struct p2 `up` 1) is on screen */
int pdfx_heard(unsigned p, unsigned id, int *out);
uint8_t *pdfx_par(unsigned p, unsigned target);
void pf_frame(uint8_t *j);
void pf_now(unsigned p);                       /* pad p (row x 4 + column) read at once (GUI) */
void pdfx_tick(const uint8_t *engine, struct pf *f);
void pdfx_quiet(const uint8_t *engine, struct pf *f);      /* with PF_WATCH, in its place */
struct lfo;
float pf_lfo_shape(const struct lfo *l, uint32_t phase);   /* lfo.c's shape() */
void pdfx_lfo_use(const uint8_t *j);           /* audio task: another reader of LFO 2 / 3 comes, in this block */
void pdfx_note(const uint8_t *engine, struct pf *f, unsigned p);   /* the sound part, before pad p's val[], once a block */
#endif
