/*
 * MAC1 .. MAC4 (2.12): four knobs a project has, 0 .. 100 %, that any setting with a "..." can follow: they are the last four
 * items of the Source list on a pad's settings and sends, and on the Delay's, the Reverb's, FX 3's and FX 4's. They are turned on
 * the Mute and Solo screens (macro.c draws them in the four side strips); a macro's own "..." gives it a CC or a MOD SEQ.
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
#include "j3.h"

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

#define MAC_NAMES 22u              /* a pad's Source list: bank 1's 17, LIVE REC, the four */
#define MAC_PAD_ROW (MAC_NAMES - MACS)
#define MAC_FXNAMES 11u            /* an FX's: stock's 7, the four */
#define MAC_FX_ROW (MAC_FXNAMES - MACS)

struct mac_knob {                  /* a knob while it turns a macro: stock's own way (FUN_080b0d54, a percent) */
    int32_t scroll[6];             /* FUN_080b0b74's: the place, its unit, the step, how many, no wrap */
    int32_t ring[17];              /* FUN_080b0cc4's: the last turns, how fast they come */
    int32_t at;                    /* the value they were set for, + 1; 0: not yet */
};
struct mac {                       /* J3 + J3_MAC, zeroed at boot */
    /* the audio task's, once a block while padfx.h's PF_MAC is open */
    float to[MACS], cur[MACS];     /* where each goes (GUI), where it is; 0 .. 1 */
    const float *seqv[MACS][3];    /* its slots' MOD SEQ values (seqsrc.c's states), 0 none; */
    float seqa[MACS][3];           /* their Amounts, -1 .. 1 */
    volatile uint32_t on;          /* bit k: on its way; k + 4: there at once (GUI: atomic or; audio: cleared) */
    volatile uint8_t seq;          /* bit k: it has a MOD SEQ (GUI) */
    /* the GUI task's */
    volatile uint8_t live;         /* something to look at (mac_frame) */
    volatile uint8_t jump;         /* a project came: its values at once */
    uint8_t up;                    /* bit k: it can be above 0: a send at fader 0 that follows it is mixed (fxsend.c) */
    uint8_t bright;                /* the four knobs turn the macros (until power-off) */
    uint8_t cc;                    /* bit k: a slot with a CC */
    uint8_t held[MACS];            /* a finger on strip k: MH_* */
    int16_t val[MACS];             /* the settings as last read */
    int16_t hx[MACS], hy[MACS], h0[MACS];     /* the finger, where it came down */
    int16_t sent[MACS];            /* the settings to[] was made from */
    uint32_t sig;                  /* the EQ record's slots as last read */
    uint32_t drawn[MACS];          /* a strip as it is on the glass (strip_now); 0: not drawn by us */
    uint8_t at[MACS][4];           /* seqsrc.c seqsrc_send's: slot i's state + 1 */
    uint16_t snd[64];              /* fxsend.c's sends (struct fxs s[] index): slot i's macro + 1 in bits 4 i .. */
    const char *names[MAC_NAMES], *fxnames[MAC_FXNAMES];     /* the two Source lists */
    struct mac_knob knob[MACS];
};
_Static_assert(sizeof(struct mac) <= J3_MAC_BYTES, "j3.h gives the macros J3_MAC_BYTES");
#define MAC(j) ((struct mac *)((uint8_t *)(uint32_t)(j) + J3_MAC))

/* ---- GUI ---- */
void mac_register(void *table);                   /* the app's registration (chopmode_b2.c) */
void mac_init(uint8_t *j);                        /* the first frame: the lists' names, the strips (seqpage.c) */
int mac_ensure(unsigned id);                      /* the setting is in the open project's record (put there, 0): 1 = it is one of the four */
void mac_set(uint8_t *j, unsigned k, int32_t v);  /* turned */
void mac_look(uint8_t *j);
const char *const *mac_pad_names(uint8_t *j, const char *const *b1, const char *lrec);     /* the 22 (liverec_ui.c) */
unsigned mac_fx_list(uint8_t *j, unsigned cell);  /* list 0x54 for the page of `cell`: how many */
/* disk task: a project's EQ record is read: its <params> (eqx.c) */
void mac_load(void *el, uint8_t *store);
int mac_opens(const uint8_t *j, unsigned k);      /* fxsend.c: macro k's `up` changed: 1 = sends follow it */
/* fxsend.c: the MOD page on (cell, dest), asked for from view v; via: a cell that opens it on the way BACK comes home from */
void fxs_mod_open(uint8_t *v, uint16_t cell, uint16_t dest, uint16_t via);

/* once a GUI frame (wavetable_b2.c wt_poll_b2): eight instructions in a project without macros */
static inline __attribute__((always_inline)) void mac_frame(uint8_t *j)
{
    const uint16_t *s = (const uint16_t *)(MAC_STORE + 0xau);     /* its settings' count; its slots' at + 0x14 */
    if (__builtin_expect(((uint32_t)(s[0] > MAC_STOCK) | s[5] | MAC(j)->live) != 0u, 0))
        mac_look(j);
}

/* ---- audio ---- */
int mac_tick(const uint8_t *engine, uint8_t *j);  /* seqsrc.c, a block with PF_MAC, before anything reads a source: 1 = the next one too */
#endif
