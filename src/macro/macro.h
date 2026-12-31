/*
 * MAC1 .. MAC4 (2.12): four knobs a project has, 0 .. 100 %, that any setting with a "..." can follow: they are the last four
 * items of the Source list on a pad's settings and sends, and on the Delay's, the Reverb's, FX 3's and FX 4's. They are turned on
 * the Mute and Solo screens (macro.c draws them in the four side strips); a macro's own "..." gives it sources of its own
 * (2.13: MAC_OWN_* below): a CC, an LFO, a MOD SEQ, a LIVE REC take, an EXP1 .. LINR of any pad.
 *
 * A NEW SETTING LISTENS TO MACROS IN ONE LINE. A macro is one of the engine's own sources (codes 0x13 .. 0x16, stock's "mod5" ..
 * "mod8", which nothing fed): its object is at MAC_OBJ(engine, k), its value, 0 .. 1, at + 4, eased, right for this block.
 *  - a setting whose slots go through padfx.c pf_global (Main+, Reverse): nothing to do, pf_global answers for the four codes;
 *  - one that reads its slots itself: `if (MAC_IS_SRC(code)) sum += amount * mac_value(engine, MAC_OF(code));` (fx34.c mods()).
 * The MOD page offers the four on every pad's, Delay's, Reverb's, FX 3's and FX 4's page (seqpage.c): nothing to do there.
 *
 * Bank 2 only: without BBEXTRA.BIN they are in no list, drawn nowhere, not registered, and nothing of this runs.
 */
#ifndef MACRO_H
#define MACRO_H
#include <stdint.h>
#include "core/j3.h"
#include "midi/pgm.h"                   /* EQ_LOOK */
#include "modulation/lfo.h"

#define MACS 4u
#define MAC_SRC 0x13u              /* the sources' codes: MAC_SRC + k */
#define MAC_IS_SRC(code) ((unsigned)(code) - MAC_SRC < MACS)
#define MAC_OF(code) ((unsigned)(code) - MAC_SRC)
#define MAC_OBJ(engine, k) ((uint8_t *)(uint32_t)(engine) + 0xd718u - 0x64u * (k))    /* (FUN_080519e0's four cases) */
#define MAC_VALUE(engine, k) (*(volatile float *)(MAC_OBJ(engine, k) + 4))
#define ENGINE_NOW (*(const volatile uint32_t *)(0x2400a9c0u + 0x9a74u))
static inline __attribute__((always_inline)) float mac_value(uint32_t engine, unsigned k) { return MAC_VALUE(engine, k); }

/* The four settings, in the open project's EQ record (FX row 2: free places, slots nobody uses, and in no .fx1 .. .fx4 file). They
   are put there when a macro is first moved: a project without macros is saved byte for byte as before */
#define P_MAC1 0xc5u               /* .. 0xc7, */
#define P_MAC4 0xdeu
#define MAC_CELL 0x320u            /* the record's cell: layer 3, row 2, */
#define MAC_ROW 2u
#define MAC_STORE (0x24020088u + 0x2fc0u + MAC_ROW * 0x18u)     /* .. its store */
#define MAC_STOCK 22u              /* the settings stock gives it: ours come after them */
#define MAC_TOP 1000
static inline __attribute__((always_inline)) int mac_index(unsigned id)
{
    return id - P_MAC1 < 3u ? (int)(id - P_MAC1) : id == P_MAC4 ? 3 : -1;
}

static inline __attribute__((always_inline)) unsigned mac_id(unsigned k) { return k == 3u ? P_MAC4 : P_MAC1 + k; }

/* 2.13: AN LFO OF THE MACRO'S OWN (one a macro, its three slots may each have it). Its four settings are those of the
   pads' LFO 2 / 3 (lfo.c: the same waves, rates, Trigs, 0 .. 1000 of a turn). They are kept in ONE number of the
   record, beside the macro's value, made so that 0, no entry, is what the LFO starts with: Sine+, 1 bar, Free, 0 %. A
   project without one is saved as in 2.12. Read and written with mac_lfo_get / mac_lfo_set, taken apart with
   mac_lfo_part / mac_lfo_with */
#define P_MACL1 0x77u              /* saved as macro1lfo .. macro4lfo */
#define P_MACL2 0x7eu
#define P_MACL3 0x81u
#define P_MACL4 0x117u
#define P_MACP_WAVE 0x5eu          /* the LFO page's four knobs (maclfo.c): in the registry only, in no store */
#define P_MACP_RATE 0x70u
#define P_MACP_TRIG 0xb0u
#define P_MACP_OFFSET 0x104u
enum { MAC_L_WAVE, MAC_L_RATE, MAC_L_TRIG, MAC_L_OFFSET, MAC_L_N };        /* the four, in the page's order */

/* 2.13: A MACRO'S OWN SOURCE LIST (list 0x54 on its page): row n is mac_own_code[n] in a slot. A source more is a line
   here, in mac_own_code and in own_name_at (macro.c); how many there are is what tells this list from an FX's */
enum {
    MAC_OWN_NONE,
    MAC_OWN_CC,
    MAC_OWN_LFO,
    MAC_OWN_SEQ,
    MAC_OWN_LREC,
    MAC_OWN_SCRIPT,
    MAC_OWN_EXP1,
    MAC_OWN_EXP2,
    MAC_OWN_PUMP,
    MAC_OWN_LINR,
    MAC_OWN_N
};
extern const uint16_t mac_own_code[MAC_OWN_N];
#define MAC_LFO_SRC 4u             /* the LFO's code: stock's "lfo1", LFO 1 on a pad */
#define MAC_CELL_NO 16u            /* LIVE REC's number for the macros' cell, MAC_CELL: after the 16 pads */

/* The two lists stock has: ours stand in the middle, right after MOD SEQ, so stock's names from there on are lower */
#define MAC_NAMES 23u              /* a pad's Source list: bank 1's 17, LIVE REC and SCRIPT, the four */
#define MAC_PAD_ROW (MAC_NAMES - MACS)
#define MAC_PAD_OURS 2u            /* .. how many of ours are in its middle, from liverec.h's LR_ROW on; */
#define MAC_PAD_SCRIPT 8u          /* .. SCRIPT's row (scr_ui.h) */
#define MAC_FXNAMES 12u            /* an FX's: stock's 7, SCRIPT, the four */
#define MAC_FX_ROW (MAC_FXNAMES - MACS)
#define MAC_FX_OURS 1u
#define MAC_FX_SCRIPT 3u
#define MAC_FX_STOCK (MAC_FX_ROW - MAC_FX_OURS)
#define MAC_FX_STOCK_NAMES (*(const uint32_t *)0x0808ccc8u)     /* those 7: the registration's literal (patches/duck.py) */
_Static_assert(MAC_OWN_N != MAC_FX_STOCK && MAC_OWN_N != MAC_FXNAMES, "seqpage.c tells the lists apart by their length");

struct mac_knob {                  /* a knob while it turns a macro: stock's own way (FUN_080b0d54, a percent) */
    int32_t scroll[6];             /* FUN_080b0b74's: the place, its unit, the step, how many, no wrap */
    int32_t ring[17];              /* FUN_080b0cc4's: the last turns, how fast they come */
    int32_t at;                    /* the value they were set for, + 1; 0: not yet */
};
#define MAC_CELLS 20u              /* what a macro can move: the 16 pads, the Delay, the Reverb, FX 3, FX 4 */
struct mac_list {                  /* maclist.c: the page that lists what a macro moves (GUI task) */
    uint8_t head, ask, left;       /* the MOD view's header, a button let go, the page left by BACK */
    uint8_t back, row;             /* the MOD page's own: the screen before it, the row it was on */
    uint8_t k;                     /* the macro */
    uint8_t at, done;              /* the next cell to read; each has been */
    uint8_t total, first;          /* its lines, the first one in sight */
    uint16_t on[MAC_CELLS], sig[MAC_CELLS];    /* a cell's slots that listen to it, their settings and Amounts */
    char name[16][25];             /* the pads', as the grid has them */
};
struct mac {                       /* J3 + J3_MAC, zeroed at boot */
    /* the audio task's, once a block while padfx.h's PF_MAC is open */
    float to[MACS], cur[MACS];     /* where each goes (GUI), where it is; 0 .. 1 */
    const float *seqv[MACS][3];    /* where its slots' values are (a MOD SEQ's state, the LFO's, an EXP's), 0 none; */
    float seqa[MACS][3];           /* their Amounts, -1 .. 1 */
    volatile uint32_t on;          /* bit k: on its way; k + 4: there at once (GUI: atomic or; audio: cleared) */
    volatile uint8_t seq;          /* bit k: it has a source of its own, a CC apart (GUI) */
    volatile uint8_t uses;         /* .. which of them need work here: MAC_USES_LFO(k), MAC_USES_TAKE(k) (GUI) */
#define MAC_TAKE_BIT 4u
#define MAC_USES_LFO(k) (1u << (k))
#define MAC_USES_TAKE(k) (1u << (MAC_TAKE_BIT + (k)))
    /* the GUI task's */
    volatile uint8_t jump;         /* a project came: its values at once */
    uint8_t up;                    /* bit k: it can be above 0: a send at fader 0 that follows it is mixed (fxsend.c) */
    uint8_t bright;                /* the four knobs turn the macros (until power-off) */
    uint8_t held[MACS];            /* a finger on strip k: H_* (macro.c), */
    int32_t finger[MACS];          /* .. which, */
    int16_t down[MACS], last[MACS];     /* .. its height as it came down, now */
    int16_t val[MACS];             /* the settings as last read */
    int16_t sent[MACS];            /* .. that to[] was made from */
    uint32_t sig;                  /* the EQ record's slots as last read */
    uint32_t drawn[MACS];          /* a strip as it is on the glass (strip_now); 0: not drawn by us */
    uint8_t at[MACS][4];           /* seqsrc.c seqsrc_send's: slot i's state + 1 */
    uint16_t snd[64];              /* fxsend.c's sends (struct fxs s[] index): slot i's macro + 1, or 8 (a script), in bits 4 i .. */
    const char *names[MAC_NAMES], *fxnames[MAC_FXNAMES];     /* the two Source lists */
    struct mac_knob knob[MACS];
    /* 2.13, a macro's own LFO and take */
    struct lfo lfo[MACS];          /* the LFOs (lfo.h's record, so the pads' shapes read it) */
    uint32_t lfo_clock;            /* the engine's sample clock when they last ran (audio) */
    uint32_t random;               /* the seed of their random numbers */
    uint8_t was_playing;           /* the transport ran then (audio) */
    uint8_t rec_slots;             /* bit k: a slot of it says LIVE REC, with a take or without (GUI) */
    uint8_t _r[2];
    const volatile uint8_t *take_flags[MACS];  /* a LIVE REC slot's lane (lr_lane_value): its LR_U_* flags, */
    const float *take_value[MACS];             /* .. where its value is, */
    float take_amount[MACS];       /* .. the slot's Amount */
    int32_t lfo_read[MACS];        /* the number the LFO's settings were read from, + 1; 0: not yet */
    const char *ownnames[MAC_OWN_N];           /* a macro's own Source list */
    uint32_t page;                 /* maclfo.c: the LFO page's object, taken at the first opening; 0 before */
    uint32_t dots;                 /* .. the rows of the MOD page that are an LFO's, a bit each, and a finger on one */
    struct mac_list list;
};
_Static_assert(sizeof(struct mac) <= J3_MAC_BYTES, "j3.h gives the macros J3_MAC_BYTES");
#define MAC(j) ((struct mac *)((uint8_t *)(uint32_t)(j) + J3_MAC))

/* ---- GUI ---- */
void mac_register(void *table);                   /* the app's registration (chopmode_b2.c) */
void mac_init(uint8_t *j);                        /* the first frame: the lists' names, the strips (seqpage.c) */
void mac_set(unsigned k, int32_t v);              /* moved: a knob, a finger, a CC (ccabs.c) */
int32_t mac_lfo_get(unsigned k);                  /* macro k's LFO: the number of its settings, */
void mac_lfo_set(unsigned k, int32_t number);     /* .. another one (maclfo.c: a knob turned) */
int32_t mac_lfo_part(int32_t number, unsigned part);      /* setting `part` (MAC_L_*) of it, always one of its list */
int32_t mac_lfo_with(int32_t number, unsigned part, int32_t value);        /* the number with that setting at `value` */

/* What a LIVE REC take on macro k records (liverec_eng.c): the hand's place, 0 .. 1. A finger on the bar, the knob and
   a CC all come to it, before the easing; a take that plays takes its place, so it is eased as the hand was */
static inline __attribute__((always_inline)) float mac_hand(const struct mac *m, unsigned k)
{
    return m->to[k];
}

/* the take on a macro, for the "..." of its strip (liverec.h mac_rec_mark says which) */
enum { MAC_TAKE_QUIET, MAC_TAKE_ARMED, MAC_TAKE_RECORDS };
void mac_look(uint8_t *j);
const char *const *mac_pad_names(uint8_t *j, const char *const *b1, const char *lrec);     /* the 23 (liverec_ui.c) */
unsigned mac_fx_list(uint8_t *j, unsigned cell);  /* list 0x54 for the page of `cell`: how many */
static inline __attribute__((always_inline)) void mac_jump(uint8_t *j)     /* a project came (ccabs.c cca_seq): no glide */
{
    MAC(j)->jump = 1;
    EQ_LOOK(j) = 1;
}
/* disk task: a project's EQ record is read: its <params> (eqx.c) */
void mac_load(void *el, uint8_t *store);
int mac_opens(const uint8_t *j, unsigned k);      /* fxsend.c: macro k's `up` changed: 1 = sends follow it */
/* fxsend.c: the MOD page on (cell, dest), asked for from view v; via: a cell that opens it on the way BACK comes home from */
void fxs_mod_open(uint8_t *v, uint16_t cell, uint16_t dest, uint16_t via);
/* maclist.c, from seqpage.c: the MOD view's page is a macro's or is not any more; its frame, its messages, its header's buttons */
void ml_rows(uint8_t *j, uint8_t *v, unsigned dots);     /* the rows that are an LFO's */
void ml_head(uint8_t *j, uint8_t *v, int on);
void ml_off(uint8_t *j, uint8_t *v);
int ml_frame(uint8_t *j, uint8_t *v);
int ml_msg(uint8_t *j, uint8_t *v, const uint16_t *msg);
int ml_click(uint8_t *j, const uint16_t *msg);
/* seqsrc.c: a macro's MOD SEQ states are had as a send's, its s[] index MAC_SEND + k; where one's value is */
int seqsrc_send(const uint8_t *fxs, unsigned b, const uint16_t *code, uint8_t *at);
const float *seqsrc_send_at(const uint8_t *fxs, unsigned at);
const float *seqsrc_pad_shape(unsigned code);     /* .. where a pad's EXP1 .. LINR (duckpad.h) is, from now on */
#define MAC_SEND 64u

/* 4 times a second (monitor.c, with the readout on): the record has more than stock's settings, or a slot: looked at from now on */
void mac_watch(void);

/* ---- audio ---- */
int mac_tick(const uint8_t *engine, uint8_t *j);  /* seqsrc.c, a block with PF_MAC, before anything reads a source: 1 = the next one too */
#endif
