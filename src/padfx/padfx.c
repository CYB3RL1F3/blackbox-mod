/*
 * The pad filter's and the pad delay's nine settings (Main+): stored, saved, modulated (2.9; 2.10: the delay's Mode and
 * its Time in ms). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2.
 *
 * STORED. An entry is in the pad's store only once it has been moved (slicedir.h's way): a pad that never used them
 * holds, copies and saves exactly what it did, and the file never says a default. Up to nine entries a pad: the pads'
 * stores have 144 places (patches/duck.py; a Slicer pad with its slices' eight Directions and these nine takes 127:
 * test_padfx.py).
 * READ (GUI task, pf_frame, once a frame, nothing until a pad has one of them). One pad a frame, its settings and its
 * slots; at once: the pad on screen, one a CC moves (ccabs.c) and one whose store is not the one it was (look: a paste,
 * a cut, CLEAR, a .clip, a load, New, a mode).
 * PLAYED (audio task, pdfx_tick, once a block). struct pf_pad val[] is what the sound reads. Only the settings with a
 * source are worked out there; the others are the GUI's numbers. The tick runs before the block's notes start: the sound
 * part calls pdfx_note before it reads a pad's, for the sources that are a note's.
 * SOURCES. As on Main's knobs, three slots a setting, the pad's twelve. Each setting is laid out as stock's own
 * parameter object, the knob as its first entry, so what reads or swaps one works on it (liverec_eng.c). Out of stock's
 * hands otherwise: its list of a pad's per-note slots has eight places, seqsrc.c keeps ours out of it. A list setting
 * goes to the nearest of its names; Time, a list for the knob, stays between two (padfx_dsp.c time_of). A MIDI CC, MIDI
 * Vol and MIDI Pan move the knob itself (ccabs.c); one it does not move (its keys all taken, or not running) is a source,
 * as on every knob.
 * NOT IN USE (2.10). A pad uses this part with its Filter On, with its delay fed (its Mode not Off and its Send over 0), or
 * with a slot that can bring either about: struct pf `used`. A slot on another of the nine does nothing alone: it stays bound, what it reads goes on (quiet, below), nothing else runs.
 * No pad does and no repeat sounds: the audio task runs 2.8's code (PF_GATE closed: seqsrc.c, insert_dsp.c, insedit.c), and the
 * GUI sleeps (PF_DOZE): one look a frame for something coming to a pad (pf_stirs), or slots that wait leaving one (pf_moved). A
 * pad whose settings are all back at their defaults holds none of them any more (shed). The others keep what they were set to, before a slice's Directions in the
 * list (pf_ensure): those are looked for from its end (stretch_dsp.c dir_word).
 */
#include <stdint.h>
#include "core/j3.h"
#include "modulation/lfo.h"
#include "stepmod/stepmod.h"
#include "modulation/duckpad.h"
#include "liverec/liverec.h"
#include "midi/ccabs.h"
#include "wavetable/wt_voice.h"
#include "padfx/padfx.h"
#include "chop/slicedir.h"
#include "stretch/stretch.h"            /* STR_TEXTURE; clipspd.h */
#include "macro/macro.h"

#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")
#define FN(a) ((a) | 1u)
typedef void (*register_list_fn)(void *table, int param, const char *label, const char *const *names, int count, const char *xml);
typedef void (*register_num_fn)(void *table, int param, int type, const char *label, int min, int max, const char *xml);
typedef void (*store_fn)(void *store, int param, int value);
#define fw_register_list ((register_list_fn)FN(0x0808c0d8))
#define fw_register_num  ((register_num_fn)FN(0x0808c12c))
#define fw_store_add     ((store_fn)FN(0x08093ef6))
#define fw_setting ((int (*)(const void *store, unsigned param))FN(0x08093e9c))
#define fw_store_set     ((store_fn)FN(0x08093ecc))   /* writes an id that is there, no other */
#define TYPE_PCT 8
#define APP      0x24020088u
#define APP_PADS (APP + 0x1840u)
#define APP_ASIDE (APP + 0x8da8u)  /* a cell of the app's own: where FUN_0809d308 puts a pad's settings aside (look) */
#define ST_ENTS  0x04              /* a store's settings {id u16, _, value i32} */
#define ST_WORD  0x08              /* its type (u8), its settings' count (u16, at + 0x0a) */
#define ST_CAP   0x0c              /* the places it has (u16) */
#define ST_MODS  0x10              /* its slots (struct mslot), their count (u16) at + 0x14 */
#define ST_NAME  0x18              /* its file's path */
#define ST_FRAMES 0x20             /* its sample's frames (0: none, or a Multisample) */
#define HEAP_TOP      (*(volatile uint32_t *)0x24000088u)
#define PERM_LOW      (*(volatile uint32_t *)0x2400008cu)
#define fw_perm_alloc ((uint32_t (*)(uint32_t, int))FN(0x0804436c))
#define fw_crit_in    ((void (*)(void))FN(0x08087fd8))   /* vPortEnterCritical */
#define fw_crit_out   ((void (*)(void))FN(0x08088024))   /* vPortExitCritical */

static const char *const mode_names[4] = {"Low", "Band", "High", "Notch"};
static const char *const filt_names[3] = {"Off", "On", "Delay"};
/* by length; T a triplet's, D dotted. padfx_dsp.c time_of has the lengths */
static const char *const sync_names[17] = {"1/64", "1/32", "1/16", "1/8T", "1/16D", "1/8", "1/4T", "1/8D", "1/4", "1/2T", "1/4D",
                                           "1/2", "1/2D", "1 bar", "2 bar", "4 bar", "8 bar"};
static const char *const delay_names[5] = {"Off", "Normal", "Sync", "PingPong", "PP Sync"};
/* Time's 536 (padfx.h pf_ms): MS1 the ten from p x 10, MS2 the five even ones, MS5 the two of a five */
#define MS(n) #n " ms"
#define MS5(p) MS(p##0), MS(p##5)
#define MS2(p) MS(p##0), MS(p##2), MS(p##4), MS(p##6), MS(p##8)
#define MS1(p) MS(p##0), MS(p##1), MS(p##2), MS(p##3), MS(p##4), MS(p##5), MS(p##6), MS(p##7), MS(p##8), MS(p##9)
#define MS10(p) MS(p##00), MS(p##10), MS(p##20), MS(p##30), MS(p##40), MS(p##50), MS(p##60), MS(p##70), MS(p##80), MS(p##90)
#define MS20(p) MS(p##00), MS(p##20), MS(p##40), MS(p##60), MS(p##80)
#define TEN(M, p) M(p##0), M(p##1), M(p##2), M(p##3), M(p##4), M(p##5), M(p##6), M(p##7), M(p##8), M(p##9)
static const char *const time_names[TIME_TOP + 1] = {
    MS(5), MS(6), MS(7), MS(8), MS(9), MS1(1), MS1(2), MS1(3), MS1(4), MS1(5), MS1(6), MS1(7), MS1(8), MS1(9),
    TEN(MS2, 1), TEN(MS2, 2),
    TEN(MS5, 3), TEN(MS5, 4), TEN(MS5, 5), TEN(MS5, 6), TEN(MS5, 7), TEN(MS5, 8), TEN(MS5, 9),
    TEN(MS10, 1), TEN(MS20, 2), TEN(MS20, 3), MS(4000)};
const char *const pf_xml[PF_N] = {"pfcutoff", "pfres", "pfmode", "pfilter", "pddiv", "pdfeedback", "pdsend", "pdtype", "pdtime"};

/* an older name of a setting (padfx.h), at a place of the registry nobody uses, with the id the setting has now: stock's
   search by name (FUN_0808e368: a file's slots) gives that id; nothing gives a name for the place's own number, so none is
   ever written */
#define REGISTRY (*(uint8_t *volatile *)0x2401f4fcu)      /* (the registering functions take it from there, not from their r0) */
static void old_name(unsigned at, const char *xml, unsigned id)
{
    uint8_t *r = REGISTRY;
    fw_register_num(r, (int)at, TYPE_PCT, "", 0, 1, xml);
    if (r)
        *(volatile uint16_t *)(r + 0x1cu * at) = (uint16_t)id;
}

void pf_register(void *t)
{
    fw_register_num(t, pf_ids[PF_CUT], TYPE_PCT, "Cutoff:", 0, 1000, pf_xml[PF_CUT]);
    fw_register_num(t, pf_ids[PF_RES], TYPE_PCT, "Res:", 0, 1000, pf_xml[PF_RES]);
    fw_register_list(t, pf_ids[PF_MODE], "Mode:", mode_names, 4, pf_xml[PF_MODE]);
    fw_register_list(t, pf_ids[PF_FILT], "Filter:", filt_names, 3, pf_xml[PF_FILT]);
    fw_register_list(t, pf_ids[PF_SYNC], "Sync:", sync_names, pf_top[PF_SYNC] + 1, pf_xml[PF_SYNC]);
    fw_register_list(t, pf_ids[PF_TIME], "Time:", time_names, TIME_TOP + 1, pf_xml[PF_TIME]);
    fw_register_num(t, pf_ids[PF_FB], TYPE_PCT, "Feedback:", 0, 1000, pf_xml[PF_FB]);
    fw_register_num(t, pf_ids[PF_SEND], TYPE_PCT, "Send:", 0, 1000, pf_xml[PF_SEND]);
    fw_register_list(t, pf_ids[PF_DMODE], "Mode:", delay_names, 5, pf_xml[PF_DMODE]);
    old_name(PF_OLD_SYNC_AT, PF_OLD_SYNC, pf_ids[PF_SYNC]);
    old_name(PF_OLD_PING_AT, PF_OLD_PING, pf_ids[PF_DMODE]);
    old_name(PF_OLD_MODE_AT, PF_OLD_MODE, pf_ids[PF_DMODE]);
}

uint8_t *j3_block_b2(void);
#define NEED_B 0x80u      /* struct pf_pad need: bound to the pad's Clip / Slicer part */
#define VT_PADVIEW 0x080f1284u     /* the pad page's view (ccvis.c); its pad at + PV_PAD */
#define PV_PAD 0xd814u

static const uint8_t *cell_of(unsigned p)
{
    return (const uint8_t *)APP_PADS + (p >> 2) * 0xf0u + (p & 3u) * 0x30u;
}

static unsigned count_of(const uint8_t *store)
{
    return *(const volatile uint16_t *)(store + ST_WORD + 2);
}

/* THE HEAD: the two bytes between the first setting's id and its value. Nothing reads or writes them; stock's copies of a
   store (memcpy: a paste, a project's cells once loaded, a .clip's) take them along, its reset leaves them. A store with
   something of ours in use has 0 there: from the moment it is put in (pf_touch), or read from a pad (read_pad). The GUI,
   as it goes to sleep, writes HEAD + p to pad p's, all of them off: a copy that brings a pad in use to one shows up as its 0 */
#define HEAD 0x7a70u
static uint16_t *head_of(const uint8_t *st)
{
    return (uint16_t *)(*(uint8_t *const *)(st + ST_ENTS) + 2u);
}
void pf_touch(uint8_t *store)
{
    *(volatile uint16_t *)head_of(store) = 0;
    pf_ask();
}

/* a setting that is in a store only while it is not at its default: the nine, a Clip's Reverse (revmod.h) */
static inline __attribute__((always_inline)) int mine(unsigned id) { return pf_index(id) >= 0 || id == P_CREV || spd_id(id) || gr_ours(id); }

static int is_dir(unsigned id)
{
    for (unsigned k = 0; k < 8u; k++)
        if (slicedir_word[k] == id)
            return 1;
    return 0;
}

/* the setting is in the store from now on (its default until the caller sets it): before stock's set, which writes only
   an id that is there. In front of the slices' Directions, which stay the last (in one go: the audio task reads those) */
static void put_in(uint8_t *store, unsigned id, int32_t def)
{
    const uint8_t *e = *(const uint8_t *const *)(store + ST_ENTS);
    unsigned i = 0, n = count_of(store);
    while (i < n && *(const uint16_t *)(e + 8u * i) != id)
        i++;
    if (i == n) {
        fw_crit_in();
        fw_store_add(store, (int)id, def);
        if (count_of(store) > n) {
            uint64_t *w = *(uint64_t **)(store + ST_ENTS), v = w[n];
            for (i = n; i && is_dir((uint16_t)w[i - 1u]); i--)
                w[i] = w[i - 1u];
            w[i] = v;
        }
        fw_crit_out();
    }
}
void pf_ensure(uint8_t *store, unsigned id)
{
    int k = pf_index(id);
    if (!mine(id) || !store)
        return;
    put_in(store, id, k < 0 ? spd_def(id) : pf_def[k]);
    if (k >= 0 && (PF_DELAY >> k & 1u))
        put_in(store, pf_ids[PF_DMODE], pf_def[PF_DMODE]);      /* (the file says it: padfx.h) */
    uint8_t *j = j3_block_b2();
    struct pf *f = j ? pf_state(j) : 0;
    uint32_t at = (uint32_t)store - APP_PADS;
    if (f && at < 4u * 0xf0u)
        __atomic_fetch_or(&f->soon, (uint16_t)(1u << (at / 0xf0u * 4u + at % 0xf0u / 0x30u)), __ATOMIC_SEQ_CST);
    pf_touch(store);
}

/* something of ours is in a pad (a setting, a slot), or may be soon (the MOD page of one of ours is up: page2.c
   p2_mod_title): the next frame makes the state, or is awake. Any task: never over an address the GUI has written meanwhile */
void pf_ask(void)
{
    uint8_t *j = j3_block_b2();
    uint32_t was = 0;
    while (j && !__atomic_compare_exchange_n((uint32_t *)(j + J3_PF), &was, PF_ASKED, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST)) {
        if (was > PF_PAGES) {                   /* (`was`: what is there now) */
            *(volatile uint8_t *)&((struct pf *)(was & ~PF_DOZE))->asked = 1;     /* first: `sleep` looks at it last */
            __atomic_fetch_and((uint32_t *)(j + J3_PF), ~PF_DOZE, __ATOMIC_SEQ_CST);
        }
        if (was != 0u && was != PF_PAGES)
            return;                             /* (asked for already, or there) */
    }
}

/* ---- GUI side ---- */
struct mslot { int32_t amount; uint16_t src, dest; int16_t slot; uint16_t _r; };

/* the state, made at the first frame after something asked for it (0: not yet; asked for again every frame) */
#define ROOM_LEFT 0x6000u      /* left free after it: no screen takes any outside a file command, and those free the Wavetable's
                                  tables first. seqclip_b2.c, saveload.c, liverec_eng.c and wt_voice.c each leave 0x10000 after a
                                  take of theirs: this one still fits in that */
_Static_assert(((sizeof(struct pf) + 15u) & ~15u) + ROOM_LEFT <= 0x10000u, "Main+, Reverse, the macros and Gran+ would wait for room for ever");
static struct pf *state(uint8_t *j)
{
    struct pf **at = (struct pf **)(j + J3_PF);
    if ((uint32_t)*at != PF_ASKED)
        return pf_state(j);
    /* a file command that uses the heap runs (wt_voice.c's `hold`): it may need all of it */
    if (*(const volatile uint8_t *)(j + J3_WT + WTA_HEAP))
        return 0;
    /* the disk task takes from the same two ends in a project load: the room looked at and the block taken in one go */
    const uint32_t need = (sizeof(struct pf) + 15u) & ~15u;
    uint32_t mem = 0;
    fw_crit_in();
    if (HEAP_TOP > PERM_LOW && HEAP_TOP - PERM_LOW >= need + ROOM_LEFT)
        mem = fw_perm_alloc(need, 1);
    fw_crit_out();
    if (!mem)
        return 0;
    for (uint32_t i = 0; i < need; i += 4u)
        *(volatile uint32_t *)(mem + i) = 0;            /* (what the power-on left is noise) */
    struct pf *f = (struct pf *)mem;
    for (unsigned p = 0; p < 16; p++)
        for (unsigned k = 0; k < PF_N; k++) {
            struct pf_par *o = &f->p[p].par[k];
            o->e[0].src = &f->p[p].base[k];
            o->e[0].amt = 1.0f;
            o->n = 1;
            o->hi = PF_LISTS >> k & 1u ? (float)pf_top[k] : 1.0f;
        }
    rv_init(f);
    gr_init(f);
    txm_init(f);
    f->shown = 16;
    *(volatile uint16_t *)(APP_ASIDE + ST_WORD + 2u) = 0;
    __asm__ volatile("dmb" ::: "memory");
    *at = f;
    return f;
}

/* a MIDI CC, MIDI Vol or MIDI Pan slot ccabs.c moves the knob for: no source */
static int moves_knob(const uint8_t *st, const struct mslot *m)
{
    return ((m->src & 0x8000u) || (m->src | 1u) == 0x1du) && cca_moves(st, m->dest, m->src);
}

/* a setting's step in val[], and there the defaults (pf_def) */
static const float unit[PF_N] = {0.001f, 0.001f, 1.0f, 1.0f, 1.0f, 0.001f, 0.001f, 1.0f, 1.0f / TIME_TOP};
struct vals { float v[PF_N]; };
static const struct vals at_rest = {{1000 * 0.001f, 500 * 0.001f, 0.0f, 0.0f, 8.0f, 400 * 0.001f, 0.0f, 0.0f, 235 * (1.0f / TIME_TOP)}};

/* a word that, turned right by one of our numbers, is negative; by seven others in ten, not */
#define BIT(k) (1u << ((pf_ids[k] - 1u) & 31u))
#define AT(id) (1u << (((id) - 1u) & 31u))
#define P_CELLMODE 0x8bu           /* 1 Clip, 2 Slicer */
#define P_STRETCH 0x14cu
#define OURS (AT(P_CSPEED) | AT(P_TXSIZE) | AT(P_TXSCAT) | AT(P_STRETCH) | 1u << ((P_CREV - 1u) & 31u) | BIT(PF_CUT) | BIT(PF_RES) | BIT(PF_MODE) | BIT(PF_FILT) | BIT(PF_SYNC) | BIT(PF_FB) | BIT(PF_SEND) | BIT(PF_DMODE) | BIT(PF_TIME))

/* ... and one of those whose other bits are not one of ours either is not looked at (three in four of them) */
#define HI(id) (1u << ((((id) >> 5) - 1u) & 31u))
#define OURS_HI (HI(P_CSPEED) | HI(P_TXSIZE) | HI(P_TXSCAT) | HI(P_STRETCH) | HI(P_CREV) | HI(pf_ids[PF_CUT]) | HI(pf_ids[PF_FILT]) | HI(pf_ids[PF_SYNC]) | HI(pf_ids[PF_FB]) | HI(pf_ids[PF_SEND]) | HI(pf_ids[PF_DMODE]) | HI(pf_ids[PF_TIME]) | HI(pf_ids[PF_RES]) | HI(pf_ids[PF_MODE]))

/* pad p's settings and slots, as they are now, to the audio side: the settings a source moves by its next block, the
   others here. A value no knob can give (a file written by hand) is held to the setting's range: val[] is an index.
   -> 1: the pad holds settings of ours, all at their defaults, and no slot on one */
static int read_pad(struct pf *f, uint8_t *j, unsigned p)
{
    const uint8_t *st = cell_of(p);
    const struct mslot *m = *(const struct mslot *const *)(st + ST_MODS);
    unsigned n = m ? *(const volatile uint16_t *)(st + ST_MODS + 4) : 0u, any = 0, moved = 0, slots = 0,     /* any, slots: a bit a setting */
             rev = 0, crev = 0,                 /* a slot on Reverse, or a Clip's row On; that row is there */
             two = 0;                           /* a slot on Texture's Grain Size or Scatter */
    int32_t speed = SPD_X1, size = TX_SIZE, scat = TX_SCAT, stretch = 0;
    struct vals v = at_rest;
    const uint32_t *e = *(const uint32_t *const *)(st + ST_ENTS);
    for (unsigned left = count_of(st); left; left--) {
        unsigned id, t;                 /* on to the next one that may be ours, by its low five bits (OURS): five instructions
                                           for each of the hundred others, a frame */
        __asm__("1: ldrh  %0, [%1], #8\n\t"
                "rors  %2, %4, %0\n\t"
                "bmi   3f\n"
                "4: subs  %3, %3, #1\n\t"
                "bne   1b\n\t"
                "b     2f\n"
                "3: lsrs  %2, %0, #5\n\t"
                "rors  %2, %5, %2\n\t"
                "bpl   4b\n"
                "2:"
                : "=&r"(id), "+r"(e), "=&r"(t), "+r"(left)
                : "r"(OURS), "r"(OURS_HI), "m"(*(const uint32_t (*)[])e)
                : "cc");
        if (!left)
            break;
        int k = pf_index(id);
        if (k >= 0) {
            int32_t x = (int32_t)e[-1], hi = pf_top[k];
            v.v[k] = (float)(x < 0 ? 0 : x > hi ? hi : x) * unit[k];
            any |= 1u << k;
            moved |= x != pf_def[k];
        } else if (spd_id(id)) {
            const int32_t x = (int32_t)e[-1];
            any |= 1u << PF_N;
            moved |= x != spd_def(id);
            *(id == P_CSPEED ? &speed : id == P_TXSIZE ? &size : &scat) = x;
        } else if (id == P_STRETCH) {
            stretch = (int32_t)e[-1];
        } else if (id == P_CREV) {
            crev = 1;
            rev = (int32_t)e[-1] > 0;
        }
    }
    if (n > 12)
        n = 0;
    struct pf_mail t[12];
    unsigned q = 0, on = 0, cc = 0, by = 0;     /* on: a slot whose source is what it is by what this part saw: a take, VEL,
                                                   KEY; by: the settings with a source (pf_sends) */
    uint32_t sig = 1;
    for (unsigned i = 0; i < n; i++) {
        int k = pf_index(m[i].dest);
        if (k < 0) {
            rev |= m[i].dest == P_REVERSE;
            two |= txm_index(m[i].dest) >= 0;
            continue;
        }
        slots |= 1u << k;
        const unsigned sw = k == PF_FILT || k == PF_SEND || k == PF_DMODE;
        if ((uint16_t)m[i].slot > 2u || !m[i].src)
            continue;
        if (moves_knob(st, &m[i])) {
            cc |= sw;
            continue;
        }
        by |= 1u << k;
        on |= LR_IS_SRC(m[i].src) || m[i].src == 0x0du || m[i].src == 0x0eu;
        t[q].code = m[i].src;
        t[q].k = (uint8_t)k;
        t[q].slot = (uint8_t)m[i].slot;
        t[q].amt = m[i].amount;
        sig = (sig ^ (uint32_t)m[i].amount ^ (uint32_t)m[i].src << 12 ^ (uint32_t)k << 28 ^ (uint32_t)m[i].slot << 9) * 0x01000193u;
        q++;
    }
    struct pf_pad *d = &f->p[p];
    const unsigned bit = 1u << p;
    by |= d->mods;                                               /* (until the audio side let go) */
    const unsigned in = f->gr.held & bit;                        /* (gr_has: a Granular pad's settings, or slots, are there) */
    const unsigned grains = in ? (unsigned)gr_read(f, j, p, st) : 0u;
    const int rest = !grains && (any | crev | in) && !(moved | slots | two | (crev & rev)), use = v.v[PF_FILT] == (float)FILT_ON || (by >> PF_FILT & 1u) || pf_sends(v.v, by) || on ||
              (q && f->shown == p);                              /* (the grey needles move) */
    if ((slots & PF_DELAY) && !(any >> PF_DMODE & 1u) && count_of(st) < *(const uint16_t *)(st + ST_CAP))
        pf_ensure((uint8_t *)(uintptr_t)st, pf_ids[PF_DMODE]);   /* (the file says it: padfx.h) */
    if (use) {                                                   /* the gate before the values: heard as soon as they are there */
        f->used |= bit;                                          /* (the audio side only reads it) */
        pf_open(j, 1);
    }
    const int mode = speed != SPD_X1 || stretch ? fw_setting(st, P_CELLMODE) : 0,      /* clipspd.inc: Clip Speed, Texture */
              model = mode == 1 || mode == 2 ? stretch : 0,
              mods = (two || f->tx.p[p].sig > 1u) && txm_read(f, j, p, st, model == STR_TEXTURE, size, scat),      /* txmod.c */
              spd = spd_want(p, mode == 1 ? speed : SPD_X1, model, mods ? 0 : size, scat);
    if (spd)
        pf_open(j, PF_SPD);
    if (rev || (f->rv.held & bit))
        rv_read(f, j, p, st);                                    /* revmod.c: its slots on Reverse */
    if (use | slots | rev | two | (unsigned)spd)
        *(volatile uint16_t *)head_of(st) = 0;
    unsigned other = 0;
#pragma GCC unroll 9
    for (unsigned k = 0; k < PF_N; k++)
        other |= d->base[k].v != v.v[k];
    if (other)                                                   /* (before and after: a tick in the middle sees what it would have, */
        __atomic_fetch_or(&f->dirty, (uint16_t)bit, __ATOMIC_SEQ_CST);     /* looking at every pad in every block) */
#pragma GCC unroll 9
    for (unsigned k = 0; k < PF_N; k++) {
        d->base[k].v = v.v[k];
        if (!(d->mods >> k & 1u))
            *(volatile float *)&d->val[k] = v.v[k];
    }
    if (other)
        __atomic_fetch_or(&f->dirty, (uint16_t)bit, __ATOMIC_SEQ_CST);
    if (!use)
        f->used &= (uint16_t)~bit;
    f->held = (uint16_t)(any | slots | two | grains ? f->held | bit : f->held & ~bit);
    f->bound = (uint16_t)(cc ? f->bound | bit : f->bound & ~bit);
    if (sig == d->sig)
        return rest;
    if (!d->sig && !q) {
        d->sig = sig;
        return rest;
    }
    if (__atomic_load_n(&f->req, __ATOMIC_ACQUIRE) & bit) {     /* the audio side has not taken the last one: next frame */
        f->seen[p].word = 0;
        return rest;
    }
    *(volatile uint8_t *)&d->nmail = PF_BUSY;
    __asm__ volatile("" ::: "memory");
    for (unsigned i = 0; i < q; i++)
        d->mail[i] = t[i];
    __asm__ volatile("" ::: "memory");
    *(volatile uint8_t *)&d->nmail = (uint8_t)q;
    d->sig = sig;
    __atomic_fetch_or(&f->req, bit, __ATOMIC_SEQ_CST);
    return rest;
}

/* the gate, for what is left (mail, repeats). -> 1 while the audio task has something to do */
static int gate(const struct pf *f, uint8_t *j)
{
    if (pf_idle(f))
        return 0;
    pf_open(j, 1);
    return 1;
}

static void look(struct pf *f, uint8_t *j);
void pf_now(unsigned p)
{
    uint8_t *j = j3_block_b2();
    struct pf *f = j ? state(j) : 0;
    if (!f)
        return;
    if (f->slept) {
        __atomic_fetch_and((uint32_t *)(j + J3_PF), ~PF_DOZE, __ATOMIC_SEQ_CST);
        look(f, j);
    }
    read_pad(f, j, p);
    gate(f, j);
}

/* THE MARK. Stock's reset of a store (FUN_08093e44: CLEAR, CUT, a paste's first half, a .clip, New) zeroes all its places,
   the unused ones too; nothing else writes an unused one, nothing reads or copies one. So a number in the last place says
   the store was not reset since. A project load: the app resets its sixteen pads as it asks for the file (FUN_0809e0d0,
   after each of the five calls of FUN_08090b78), and copies the loaded stores over them once it has them (FUN_08090c9c,
   the places in use only): the reset is what is seen, before anything of the new project plays. Put there only while that
   place is unused, and never over a setting: the disk task may be filling the store meanwhile (an exclusive store fails
   once another task has run) */
#define MARK 0x46503239u
static uint32_t *mark_of(const uint8_t *st, unsigned cap)
{
    return (uint32_t *)(*(uint8_t *const *)(st + ST_ENTS) + 8u * cap - 4u);
}
static int mark(const uint8_t *st, unsigned cap)
{
    uint32_t fail = 1, n;
    __asm__ volatile("ldrex %1, [%2]\n\t"
                     "ldrh  %1, [%3]\n\t"
                     "cmp   %1, %4\n\t"
                     "bhs   1f\n\t"
                     "strex %0, %5, [%2]\n"
                     "1:"
                     : "+&r"(fail), "=&r"(n)
                     : "r"(mark_of(st, cap)), "r"(st + ST_WORD + 2), "r"(cap), "r"(MARK)
                     : "cc", "memory");
    return !fail;
}

/* what the pad plays, as a number: its sample's frames; a Multisample, which has none, its folder's name. 0: neither.
   (A save under another name moves the files, not the name; the frames are 0 from a new sample's pick to its arrival) */
static uint32_t content(const uint8_t *st)
{
    uint32_t n = *(const volatile uint32_t *)(st + ST_FRAMES), h = 0;
    const uint8_t *s = *(const uint8_t *const *)(st + ST_NAME);
    if (n || st[ST_WORD] != 3u || !s)
        return n;
    for (unsigned i = 0; i < 255u && s[i]; i++)
        h = s[i] == '\\' ? 0u : (h ^ s[i]) * 0x01000193u;
    return h;
}

/* A pad that goes from one kind of store to another (a WAV or a recording on an Oscillator pad, a recording over a
   sample) keeps its settings: FUN_0809d308 puts them aside, makes the store anew and sets those the new kind begins
   with. Ours are in no kind: from aside to the pad, here */
static void bring_over(uint8_t *st)
{
    const uint8_t *e = *(const uint8_t *const *)(APP_ASIDE + ST_ENTS);
    for (unsigned i = 0, n = count_of((const uint8_t *)APP_ASIDE); i < n; i++, e += 8) {
        unsigned id = *(const uint16_t *)e;
        if (!mine(id))
            continue;
        pf_ensure(st, id);
        fw_store_set(st, (int)id, *(const int32_t *)(e + 4));
    }
}

/* pad p is another, or had a setting or a slot come or go (a function of its own: look's loop, all the pads in a frame, keeps its registers) */
static __attribute__((noinline)) void read_new(struct pf *f, uint8_t *j, unsigned p)
{
    const unsigned bit = 1u << p;
    f->gr.held = (uint16_t)(gr_has(cell_of(p)) || (f->gr.used & bit) || f->gr.p[p].sig > 1u ? f->gr.held | bit : f->gr.held & ~bit);
    read_pad(f, j, p);                                        /* (nothing left, but the audio side still has it: gr_read tells it) */
}

/* the pads that are not what they were at the last frame: read now, and the old repeats go when what the pad plays was
   taken away or is another (a setting, a slot or a mode: they ring on). After a sleep: than they were before it. A mode's
   settings put aside are then that of the pad their head names, not of one that was emptied meanwhile */
static void look(struct pf *f, uint8_t *j)
{
    unsigned go = 0, aside = count_of((const uint8_t *)APP_ASIDE), whose = aside ? *head_of((const uint8_t *)APP_ASIDE) - HEAD : 16u;
    if (!f->slept || whose > 15u)
        whose = 16u;                                         /* (any that is new) */
    f->slept = 0;
    for (unsigned p = 0; p < 16; p++) {
        const uint8_t *st = cell_of(p);
        struct pf_seen *s = &f->seen[p];
        unsigned cap = *(const uint16_t *)(st + ST_CAP), bit = 1u << p, slots = *(const uint16_t *)(st + ST_MODS + 4);
        if (!cap || !*(const uint32_t *)(st + ST_ENTS))
            continue;
        uint32_t word = *(const volatile uint32_t *)(st + ST_WORD) ^ slots << 8, what = s->what;
        int full = word >> 16 >= cap, kept = !full && *(const volatile uint32_t *)mark_of(st, cap) == MARK;
        if (f->held & bit)
            what = content(st);
        if ((kept || full) && word == s->word && what == s->what)
            continue;
        int gone = !full && (f->marked & bit ? !kept : s->word >> 16 >= cap);     /* (every place in use has no mark) */
        if (gone && aside && (whose == p || whose == 16u))
            bring_over((uint8_t *)st);
        if (gone || (what != s->what && s->what))
            go |= bit;
        s->word = word;
        s->what = f->held & bit ? what : 0u;
        f->marked = (uint16_t)(!full && (kept || mark(st, cap)) ? f->marked | bit : f->marked & ~bit);
        read_new(f, j, p);
    }
    if (aside)
        *(volatile uint16_t *)(APP_ASIDE + ST_WORD + 2u) = 0;
    if (go && (PF_GATE(j) & 1u))                              /* (closed: nothing sounds) */
        __atomic_fetch_or(&f->drop, (uint16_t)go, __ATOMIC_SEQ_CST);
}

/* pad p's settings of ours, all at their defaults: out of its list, as if they had never been moved. In one go for the
   tasks that read it. The mark is put again: a full store had none, and this is no reset */
static void shed(struct pf *f, unsigned p)
{
    uint8_t *st = (uint8_t *)cell_of(p);
    uint64_t *e = *(uint64_t **)(st + ST_ENTS);
    unsigned i = 0, n = count_of(st);
    while (i < n && !mine((uint16_t)e[i]))
        i++;
    fw_crit_in();
    if (n == count_of(st)) {
        unsigned to = i;
        for (; i < n; i++)
            if (!mine((uint16_t)e[i]))
                e[to++] = e[i];
        *(volatile uint16_t *)(st + ST_WORD + 2u) = (uint16_t)to;
    }
    fw_crit_out();
    f->seen[p].word = *(const volatile uint32_t *)(st + ST_WORD) ^ (uint32_t)*(const uint16_t *)(st + ST_MODS + 4) << 8;
    f->marked = (uint16_t)(mark(st, *(const uint16_t *)(st + ST_CAP)) ? f->marked | 1u << p : f->marked & ~(1u << p));
    f->gr.held &= (uint16_t)~(1u << p);
}

/* No pad in use for a while, each read twice since: every pad's head is written, and the frames to come only look at those
   (pf_stirs), until pf_ask or one of them ends it. Before this `look` has seen what came to a pad; what comes later brings
   its own head (the copies are this task's; pf_ask is any's) */
#define CALM 36u
static void sleep(struct pf *f, uint8_t *j)
{
    f->calm = CALM - 16u;                                    /* (not now: again in 16 frames) */
    for (unsigned p = 0; p < 16u; p++)
        if (!*(const uint32_t *)(cell_of(p) + ST_ENTS))
            return;
    for (unsigned p = 0; p < 16u; p++) {
        f->head[p] = head_of(cell_of(p));
        *(volatile uint16_t *)f->head[p] = (uint16_t)(HEAD + p);
    }
    f->slept = 1;
    uint32_t at = (uint32_t)f;
    __atomic_compare_exchange_n((uint32_t *)(j + J3_PF), &at, at | PF_DOZE, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
    if (*(volatile uint8_t *)&f->asked)                      /* (pf_ask, just before it) */
        __atomic_fetch_and((uint32_t *)(j + J3_PF), ~PF_DOZE, __ATOMIC_SEQ_CST);
}

/* the heads' distances from HEAD, by bytes, added up: 0 + 1 + .. + 15 while they are as `sleep` wrote them, more than that
   with a 0 among them; and a mode's settings aside (bring_over) */
#define HEADS_OFF __builtin_offsetof(struct pf, head)
_Static_assert((HEAD >> 8) + (HEAD & 0xffu) > 120u && (HEAD & 0xfu) == 0u, "a head of 0 is further than all the others");
__attribute__((naked)) int pf_stirs(uint32_t word __attribute__((unused)))
{
    __asm__("movw  r1, %[off]\n\t"
            "add   r0, r1\n\t"
            "movw  r1, %[head]\n\t"
            "mvn   r2, #119\n\t"
            "push  {r4-r9}\n\t"
            "ldmia r0!, {r3-r9, r12}\n\t"
#define L(r) "ldrh " r ", [" r "]\n\tusada8 r2, " r ", r1, r2\n\t"
            L("r3") L("r4") L("r5") L("r6") L("r7") L("r8") L("r9") L("r12")
            "ldmia r0, {r3-r9, r12}\n\t"
            L("r3") L("r4") L("r5") L("r6") L("r7") L("r8") L("r9") L("r12")
#undef L
            "pop   {r4-r9}\n\t"
            "movw  r1, %[lo]\n\t"
            "movt  r1, %[hi]\n\t"
            "ldrh  r1, [r1]\n\t"
            "orr   r0, r1, r2\n\t"
            "bx    lr"
            :: [off] "i"(HEADS_OFF - PF_DOZE), [head] "i"(HEAD), [lo] "i"((APP_ASIDE + ST_WORD + 2u) & 0xffffu),
               [hi] "i"((APP_ASIDE + ST_WORD + 2u) >> 16));
}

/* asleep, with slots that wait: one of their pads is another, or lost some (CLEAR, CUT, a load of one without: stock's reset leaves
   the head as it is) */
int pf_moved(uint32_t word)
{
    const struct pf *f = (const struct pf *)(word & ~PF_DOZE);
    unsigned a = f->modp, m = f->marked;
    const struct pf_seen *s = f->seen;
    for (const uint8_t *st = (const uint8_t *)APP_PADS; a; a >>= 4, m >>= 4, s += 4, st += 0xf0)
#pragma GCC unroll 4
        for (unsigned i = 0; i < 4u; i++) {
            const uint8_t *c = st + 0x30u * i;
            if ((a >> i & 1u) &&
                ((*(const volatile uint32_t *)(c + ST_WORD) ^ (uint32_t)*(const uint16_t *)(c + ST_MODS + 4) << 8) != s[i].word ||
                 ((m >> i & 1u) && *(const volatile uint32_t *)mark_of(c, *(const uint16_t *)(c + ST_CAP)) != MARK)))
                return 1;
        }
    return 0;
}

#define GUI_PTR (*(uint8_t *volatile *)0x24002e6cu)
#define GUI_VIEW 0x2b4
#define MODV 0x83f58u              /* the MOD page's view: its cell, its target */
#define MODV_REF 0x9e4cu
#define MODV_TARGET 0x9e50u
#define PV_PAGE 0xf6ccu            /* the pad page's page: 0 Main (page2.h: with `up` 1, Main+) */
int pf_shown(void)
{
    const uint8_t *gui = GUI_PTR, *w = gui ? *(uint8_t *const *)(gui + GUI_VIEW) : 0;
    return w && *(const uint32_t *)w == VT_PADVIEW && !*(const uint32_t *)(w + PV_PAGE);
}
void pf_frame(uint8_t *j)
{
    const uint8_t *gui = GUI_PTR, *w = gui ? *(uint8_t *const *)(gui + GUI_VIEW) : 0, *mv = gui + MODV;
    int mod = w && w == mv;
    struct pf *f = state(j);
    if (!f)
        return;                                /* no pad has any of it (the usual project) */
    if (*(const uint32_t *)(j + J3_PF) & PF_DOZE)
        __atomic_fetch_and((uint32_t *)(j + J3_PF), ~PF_DOZE, __ATOMIC_SEQ_CST);
    f->calm++;
    if (f->asked)
        f->asked = f->calm = 0;
    look(f, j);
    /* the pad on screen (its page, its MOD page): a turn there at once */
    int pads = w && *(const uint32_t *)w == VT_PADVIEW;
    unsigned id = mod ? *(const uint16_t *)(mv + MODV_REF) : pads ? *(const uint16_t *)(w + PV_PAD) : 0xffffu;
    unsigned at = id & 0xffccu ? 16u : (id >> 4) * 4u + (id & 3u);
    int ours = mod ? pf_index(*(const uint16_t *)(mv + MODV_TARGET)) >= 0          /* (one of our settings is on screen) */
                   : pads && j[J3_PAGE2] == 1u && !*(const uint32_t *)(w + PV_PAGE);
    int rev = mod && *(const uint16_t *)(mv + MODV_TARGET) == P_REVERSE;       /* (revmod.c: a slot may come now) */
    unsigned p = j[J3_FXS + 8u] & 15u;         /* fxsend.c's turn (struct fxs scan): the pad whose store it reads next */
    f->shown = (uint8_t)(ours ? at : 16u);
    if (read_pad(f, j, p) && !((f->soon | f->snd.have) >> p & 1u) && !(ours && p == at))     /* (soon: a knob's message on its way) */
        shed(f, p);
    if (f->soon >> p & 1u)
        __atomic_fetch_and(&f->soon, (uint16_t)~(1u << p), __ATOMIC_SEQ_CST);
    if (at < 16u && at != p)
        read_pad(f, j, at);
    if (gate(f, j) || (PF_GATE(j) & (1u | PF_SPD)) || f->bound || ours || f->rv.held || f->gr.held || rev)
        f->calm = 0;
    else if (f->calm >= CALM)
        sleep(f, j);
}

/* ---- audio side ---- */
const void *seqsrc_state(unsigned p, unsigned target, unsigned slot, unsigned code);   /* seqsrc.c (code 0: given back) */
void seqsrc_rest(struct pf *f, uint8_t *j, unsigned p, int on);                        /* seqsrc.c (MOD SEQ, at rest or not) */
void fxs_lfo_gone(const uint8_t *j3, struct lfo_state *ls, unsigned p, unsigned gone);   /* fxsend.c */
uint8_t *master_block_b2(void);
enum { L_VEL, L_KEY, L_LFO, L_ENV };
#define ENG_LAST_SEQ 0x12810u
#define PAD_STEP 0x1390u
#define CELL_A 0xdc0u
#define LAYER 0x410u
#define PADS_VT 0x080d0890u
#define MIDI_OBJ (*(const uint8_t *const volatile *)0x240445d0u)

/* liverec_eng.c: the parameter object of pad p's `target`, 0 if it is none of ours (or there is no state yet) */
uint8_t *pdfx_par(unsigned p, unsigned target)
{
    uint8_t *j = j3_block_b2();
    struct pf *f = j ? pf_state(j) : 0;
    int k = pf_index(target);
    if (f && gr_index(target) >= 0)
        return (uint8_t *)&f->gr.p[p & 15u].par[gr_index(target)];
    if (f && txm_index(target) >= 0)
        return (uint8_t *)&f->tx.p[p & 15u].par[txm_index(target)];
    return !f ? 0 : target == P_REVERSE ? (uint8_t *)&f->rv.p[p & 15u].par : k >= 0 ? (uint8_t *)&f->p[p & 15u].par[k] : 0;
}

/* ccvis.c: 1 if setting id of pad p has a source, *out = what is heard, in the setting's units. GUI task */
int pdfx_heard(unsigned p, unsigned id, int *out)
{
    uint8_t *j = j3_block_b2();
    const struct pf *f = j ? pf_state(j) : 0;
    int k = pf_index(id);
    if (f && p < 16u && gr_index(id) >= 0)
        return gr_heard(f, p, (unsigned)gr_index(id), out);
    if (!f || k < 0 || p > 15u || !(f->p[p].mods >> k & 1u))
        return 0;
    float v = *(const volatile float *)&f->p[p].val[k];
    *out = (int)(PF_LISTS >> k & 1u ? v + 0.5f : v * (float)pf_top[k] + 0.5f);
    return 1;
}

static const uint8_t *pad0_of(const uint8_t *engine)
{
    uint32_t p = *(const uint32_t *)(engine + ENG_LAST_SEQ);
    for (unsigned i = 0; i < 2; i++) {
        if ((p & 3u) || p - 0xc0000000u >= 0x4000000u - 0x15000u)
            return 0;
        p = *(const uint32_t *)(p + 0x10);
    }
    return !(p & 3u) && p - 0xc0000000u < 0x4000000u - 0x15000u && *(const uint32_t *)p == PADS_VT ? (const uint8_t *)p : 0;
}

/* the source of `code` for a pad (B: its Clip / Slicer part; its Sample part CELL_A on), of those that are not a note's and
   need nothing made for them: 0 none. As stock binds them: Mod Wheel, pitch bend and MIDI Vol / Pan of the pad's own MIDI In
   (FUN_080596b0's copies in the part that plays), the duck shapes on pad 1 (duck.c); a CC's 0..1 copy (ccabs.c's header); the
   macros. (A setting that asks here listens to all of them) */
const void *pf_global(const uint8_t *engine, const uint8_t *B, unsigned code)
{
    int b = B[0x29];
    const uint8_t *P = b ? B : B + CELL_A;
    if (code & 0x8000u) {
        const uint8_t *midi = MIDI_OBJ, *t;
        unsigned cc = code & 0x7fu;
        if (cc > 0x77u || (uint32_t)midi - 0xc0000000u >= 0x4000000u - 0x400u || ((uint32_t)midi & 3u) ||
            !(t = *(const uint8_t *const *)(midi + 0x2b4u + (code >> 5 & 0x3cu))))
            return 0;
        return t + 8u * cc;
    }
    switch (code) {
    case 0x19: return P + (b ? 0xb60 : 0x13c);
    case 0x1a: return P + (b ? 0xb48 : 0x124);
    case 0x1c: return P + (b ? 0xb50 : 0x12c);
    case 0x1d: return P + (b ? 0xb58 : 0x134);
    case 0x12: return engine + 0xd600;
    case 0x11: return engine + 0xd664;
    case 0x10: return engine + 0xd6c8;
    case 0x0f: return engine + 0xd72c;
    case MAC_SRC: case MAC_SRC + 1u: case MAC_SRC + 2u: case MAC_SRC + 3u:
        return MAC_OBJ(engine, MAC_OF(code));           /* MAC1 .. MAC4 (macro.h) */
    }
    return 0;
}

/* ... and any of them, on slot `slot` of setting k of pad p */
static const void *source(const uint8_t *engine, const uint8_t *B, struct pf_pad *d, unsigned p, unsigned k, unsigned slot, unsigned code)
{
    uint8_t *m;
    if (code & 0x8000u)
        return pf_global(engine, B, code);
    switch (code) {
    case 0x0d: d->need |= 1u << L_VEL; return &d->lat[L_VEL];
    case 0x0e: d->need |= 1u << L_KEY; return &d->lat[L_KEY];
    case 4:    d->need |= 1u << L_LFO; return &d->lat[L_LFO];
    case 1:    d->need |= 1u << L_ENV; return &d->lat[L_ENV];
    case 5: case 6:
        if (!(m = master_block_b2()))
            return 0;
        d->lfos |= 1u << (code - 5u);
        return &((struct lfo_state *)(m + LFO_OFFSET))->l[p][code - 5u];
    }
    const void *g = pf_global(engine, B, code);
    return g ? g : seqsrc_state(p, pf_ids[k], slot, code);          /* MOD SEQ, SCRIPT, EXP .. LINR of another pad */
}

static __attribute__((noinline)) void bind(const uint8_t *engine, const uint8_t *B, struct pf *f, unsigned p)
{
    struct pf_pad *d = &f->p[p];
    d->need = B[0x29] ? NEED_B : 0u;                    /* the part the pointers below are of */
    unsigned mods = 0, nmail = d->nmail, lfos = d->lfos;
    d->lfos = 0;
    uint32_t seqs = 0;
    const unsigned was = d->mods;                       /* (the others have the knob alone, as state() made them) */
    for (unsigned a = was; a; a &= a - 1u) {
        struct pf_par *o = &d->par[__builtin_ctz(a)];
        o->e[1].src = o->e[2].src = o->e[3].src = 0;
    }
    for (unsigned i = 0; i < nmail; i++)
        if (STEPMOD_IS_SRC(d->mail[i].code))
            seqs |= 1u << (d->mail[i].k * 3u + d->mail[i].slot);
    for (uint32_t gone = d->seqs & ~seqs; gone; gone &= gone - 1u) {     /* a MOD SEQ slot no more: its state is given back */
        unsigned at = (unsigned)__builtin_ctz(gone);
        seqsrc_state(p, pf_ids[at / 3u], at % 3u, 0);
    }
    d->seqs = seqs;
    for (unsigned i = 0; i < nmail; i++) {
        const struct pf_mail *t = &d->mail[i];
        if (LR_IS_SRC(t->code)) {                       /* below, once the others are in place */
            mods |= 1u << t->k;
            continue;
        }
        const void *src = source(engine, B, d, p, t->k, t->slot, t->code);
        if (!src)
            continue;
        d->par[t->k].e[t->slot + 1u].src = src;
        d->par[t->k].e[t->slot + 1u].amt = (float)t->amt * (PF_LISTS >> t->k & 1u ? 0.001f * (float)pf_top[t->k] : 0.001f);
        mods |= 1u << t->k;
    }
    if (lfos & ~d->lfos) {                              /* LFO 2 / 3 no longer read here: worked out no more */
        uint8_t *m = master_block_b2(), *j = j3_block_b2();
        if (m && j)
            fxs_lfo_gone(j, (struct lfo_state *)(m + LFO_OFFSET), p, lfos & ~d->lfos);
    }
    for (unsigned a = was | mods; a; a &= a - 1u) {
        unsigned k = (unsigned)__builtin_ctz(a);
        struct pf_par *o = &d->par[k];
        unsigned n = 0;
        for (unsigned s = 0; s < 4; s++)
            if (o->e[s].src)
                o->ord[n++] = (uint8_t)s;
        o->n = n;
        if (!(mods >> k & 1u))
            d->val[k] = d->base[k].v;
    }
    d->mods = (uint16_t)mods;
    __atomic_fetch_or(&f->dirty, (uint16_t)(1u << p), __ATOMIC_SEQ_CST);
    for (unsigned i = 0; i < nmail; i++) {
        const struct pf_mail *t = &d->mail[i];
        if (!LR_IS_SRC(t->code))
            continue;
        const uint8_t *P = B[0x29] ? B : B + CELL_A;    /* the slot's setup, as the control tick would hand it over */
        struct { uint32_t type, z4, id, target, slot; uint16_t code; int16_t amt; } c =
            {0x3a, 0, *(const uint32_t *)(P + 0x18), pf_ids[t->k], t->slot, t->code, (int16_t)t->amt};
        lr_setup_pad((uint8_t *)(uintptr_t)P, (uint8_t *)&c, 1);
        lr_setup_end();
    }
    f->modp = (uint16_t)(mods ? f->modp | 1u << p : f->modp & ~(1u << p));
}

/* VEL, KEY, LFO 1 and ENV are a note's: the pad's newest one (as fxsend.c's LFO 1). The first three stay where the last
   note left them while the repeats ring; ENV falls to 0 with it */
static void latch(const uint8_t *B, struct pf_pad *d)
{
    if (B[0x29]) {
        /* two layers, 0x410 apart, each with its own sources. + 0x260: busy; + 0x340: when its note started, 64 bits
           (0x080659ea: a third note takes the older of the two). After the newest one's end, LFO 1 and ENV are the
           other's, if it still sounds */
        const uint32_t *t = (const uint32_t *)(B + 0x340), *u = (const uint32_t *)(B + 0x340 + LAYER);
        int64_t t0 = (int64_t)((uint64_t)t[1] << 32 | t[0]), t1 = (int64_t)((uint64_t)u[1] << 32 | u[0]);
        const uint8_t *L = B + (t1 > t0 || (t1 == t0 && B[0x260 + LAYER]) ? LAYER : 0u);
        d->lat[L_VEL].v = *(const float *)(L + 0x2ac);
        d->lat[L_KEY].v = *(const float *)(L + 0x2b4);
        if (!L[0x260]) {
            const uint8_t *O = L == B ? B + LAYER : B;
            L = O[0x260] ? O : L;
        }
        d->lat[L_LFO].v = *(const float *)(L + 0x38c);
        d->lat[L_ENV].v = *(const float *)(L + 0x4e0);
        return;
    }
    /* + 0x2c: the pad's sounding voices in the order they started, + 0x6c of them (FUN_08058548 appends: the newest is the
       LAST, not + 0x2c itself); a voice's + 8: its number, one more at every start */
    const uint8_t *A = B + CELL_A, *pool = *(const uint8_t *const *)(A + 0x24);
    unsigned n = *(const uint32_t *)(A + 0x6c);
    const uint8_t *v = n - 1u < 16u ? ((const uint8_t *const *)(A + 0x2c))[n - 1u] : 0;
    if (v >= pool && v < pool + 32 * 0x540 && v[0x2c] && *(const uint32_t *)(v + 4) == *(const uint32_t *)(A + 0x18)) {
        uint32_t no = *(const uint32_t *)(v + 8);
        if ((int32_t)(no - d->last) >= 0) {           /* (an older note, once the newest is over, changes neither) */
            d->last = no;
            d->lat[L_VEL].v = *(const float *)(v + 0x88);
            d->lat[L_KEY].v = *(const float *)(v + 0x90);
        }
        d->lat[L_LFO].v = *(const float *)(v + 0x524);
        d->lat[L_ENV].v = *(const float *)(v + 0x50);
    } else
        d->lat[L_ENV].v = 0.0f;
}

/* val[] of pad d's settings that have a source: the knob and its slots, held to the range, a list to the nearest of its
   names (PF_LISTS) */
static void sum(struct pf_pad *d)
{
    for (unsigned a = d->mods; a; a &= a - 1u) {
        unsigned k = (unsigned)__builtin_ctz(a);
        struct pf_par *o = &d->par[k];
        __asm__("" : "+r"(o));                          /* (its address once: every block pays for this loop) */
        float y = 0.0f, x = o->e[0].src ? ((const struct pf_src *)o->e[0].src)->v : 0.0f;
#pragma GCC unroll 3
        for (unsigned s = 1; s < 4; s++)
            if (o->e[s].src)
                y += o->e[s].amt * ((const struct pf_src *)o->e[s].src)->v;
        x += y;
        x = x < 0.0f ? 0.0f : x > o->hi ? o->hi : x;
        if (PF_LISTS >> k & 1u)
            x = (float)(int)(x + 0.5f);
        d->val[k] = o->last = x;
    }
}

/* pad p's Clip / Slicer part (its Sample part: CELL_A on) */
static const uint8_t *part_of(const uint8_t *P0, unsigned p)
{
    return P0 + ((p & 3u) * 4u + (p >> 2)) * PAD_STEP;
}

/* the sources in place are of the part the pad plays with now */
static int bound_to(const struct pf_pad *d, const uint8_t *B)
{
    return !(d->need & NEED_B) == !B[0x29];
}

/*
 * QUIET: pads with slots bound and neither filter nor delay in use. Nothing of theirs is worked out, but the sources that have a
 * course of their own keep it, so that the block one of the two comes on in finds each where it would be:
 * - LFO 2 / 3: lfo.c's own step below, in its place in the block, without its value (lfo_now works it out). If any other LFO 2 / 3
 *   runs, lfo.c works ours out with it: Random's and Drift's draws are one row for all, in the pads' order;
 * - a Sample pad's newest note is gone with its end, LFO 1 (an insert may ring on), VEL and KEY (a slot that comes later) are its
 *   own still: with LFO 1 or ENV read, its four are latched while one sounds. A Clip / Slicer pad's always: it may be a
 *   Sample pad when they are read next;
 * - MOD SEQ: seqsrc.c seqsrc_rest. With a Glide it is followed as any other;
 * - the CCs, the duck shapes: the engine's, read where they are.
 * VEL and KEY (the newest note's, over or not) and a LIVE REC take keep their pad in use.
 */
#define P_LFO2 0x1a9u              /* lfo.c P_LFO: LFO 2's Wave, Rate, Trig, Offset, then LFO 3's */
#define DUCK_TRIGS (*(volatile const uint16_t *)(0x2405ff70u + 14))

/* lfo.c shape(), as it is there (its float operations and its build options: the same bits) */
static float l_exp2(float x)
{
    if (x < -30.0f)
        return 0.0f;
    int i = (int)x - (x < 0.0f);
    float f = x - (float)i, p = 1.0f + f * (0.6565f + f * 0.3435f);
    union { float f; uint32_t u; } v;
    v.u = (uint32_t)(i + 127) << 23;
    return v.f * p;
}
__attribute__((noinline, optimize("Os"))) float pf_lfo_shape(const struct lfo *l, uint32_t phase)
{
    float x = (float)phase * (1.0f / 4294967296.0f), y;
    switch (l->wave) {
    case 0:  return 2.0f * x - 1.0f;
    case 1:  return 1.0f - 2.0f * x;
    case 2:  return x < 0.5f ? 4.0f * x - 1.0f : 3.0f - 4.0f * x;
    case 3:  return x < 0.5f ? 2.0f * x : 2.0f - 2.0f * x;
    case 4:
    case 5:
        y = (float)(int32_t)phase * (1.0f / 2147483648.0f);
        y = 4.0f * y * (1.0f - (y < 0.0f ? -y : y));
        return l->wave == 4 ? y : 0.5f + 0.5f * y;
    case 6:  return x < 0.5f ? 1.0f : -1.0f;
    case 7:  return x < 0.5f ? 1.0f : 0.0f;
    case 8:  return l->from;
    case 9:  return l_exp2(-7.2f * x);
    case 10: return l_exp2(-7.2f * (1.0f - x));
    case 11: return l->from + (l->to - l->from) * x * x * (3.0f - 2.0f * x);
    default: return 0.0f;
    }
}

/* pad p's two, as lfo.c had them at the end of the last block it ran: what the quiet blocks leave out */
static void lfo_now(struct lfo_state *s, unsigned p)
{
    for (unsigned k = 0; k < 2u; k++) {
        struct lfo *l = &s->l[p][k];
        l->value = pf_lfo_shape(l, l->phase + l->offset);
    }
}

static inline float l_rnd(uint32_t *s)
{
    *s = *s * 1664525u + 1013904223u;
    return (float)(int32_t)*s * (1.0f / 2147483648.0f);
}

/* pad p's eight LFO settings, as lfo.c reads one pad's a block */
static void lfo_set(struct pf *f, struct lfo *l, unsigned p)
{
    const uint8_t *st = cell_of(p);
    const uint32_t *e = *(const uint32_t *const *)(st + ST_ENTS);
    unsigned n = count_of(st), i = f->at[p];
    int32_t v[8];
    for (int again = 0; again < 2; again++) {
        unsigned k = 0;
        if (i + 8u <= n)
            while (k < 8u && (uint16_t)e[2u * (i + k)] == P_LFO2 + k)
                k++;
        if (k == 8u)
            break;
        for (i = 0; i < n && (uint16_t)e[2u * i] != P_LFO2; i++)
            ;
        if (again || i + 8u > n)
            i = 255;
    }
    f->at[p] = (uint8_t)i;
    for (unsigned k = 0; k < 8u; k++)
        v[k] = i + 8u <= n ? (int32_t)e[2u * (i + k) + 1u] : fw_setting(st, P_LFO2 + k);     /* (not in a row: one by one) */
    for (int k = 0; k < 2; k++, l++) {
        const uint32_t *x = (const uint32_t *)&v[4 * k];
        l->wave = (uint8_t)(x[0] < 12u ? x[0] : 4u);
        l->rate = (uint8_t)(x[1] < 15u ? x[1] : 5u);
        l->trig = (uint8_t)(x[2] < 3u ? x[2] : 0u);
        l->offset = (x[3] > 1000u ? 1000u : x[3]) * 4294967u;
    }
}

/* lfo_tick (lfo.c), for the pads in `on` (bit pad x 2 + k), all it does but the values */
static __attribute__((noinline)) void lfo_run(const uint8_t *engine, struct pf *f, struct lfo_state *s, uint32_t on)
{
    static const float beats[15] = {128.0f, 64.0f, 32.0f, 16.0f, 8.0f, 4.0f, 2.0f, 4.0f / 3.0f, 1.0f,
                                    2.0f / 3.0f, 0.5f, 1.0f / 3.0f, 0.25f, 1.0f / 6.0f, 0.125f};
    const uint32_t trigs = DUCK_TRIGS;
    uint32_t step = *(const uint32_t *)engine - s->last;
    if (step > 4800u)
        step = 0;
    const unsigned q = s->scan++ & 15u;
    lfo_set(f, s->l[q], q);                             /* (any pad's, as lfo.c: one that gets its slot later starts at its own rate) */
    const float per_frame = s->bpm * (4294967296.0f / (60.0f * 48000.0f));
    for (on = (on | on >> 1) & 0x55555555u; on; on &= on - 1u) {
        const unsigned p2 = (unsigned)__builtin_ctz(on);
        struct lfo *l = s->l[p2 >> 1];
        const uint32_t hit = trigs >> (p2 >> 1) & 1u;
        for (int k = 0; k < 2; k++, l++) {
            if (hit && l->trig != 0u) {
                l->phase = 0;
                l->done = 0;
                l->from = l->to;
                l->to = l_rnd(&s->rng);
            } else if (!l->done) {
                uint32_t inc = (uint32_t)(per_frame / beats[l->rate] * (float)step), before = l->phase;
                l->phase += inc;
                if (l->phase < before) {
                    if (l->trig == 2u) {
                        l->done = 1;
                        l->phase = 0xffffffffu;
                    } else {
                        l->from = l->to;
                        l->to = l_rnd(&s->rng);
                    }
                }
            }
        }
    }
}

/* act: the LFOs lfo.c runs, all of them read here too. What nothing else reads is let go: what is left */
static __attribute__((noinline)) uint32_t lfos_whose(const struct pf *f, struct lfo_state *s, uint32_t act)
{
    const uint8_t *j = *(const uint8_t *const *)((const uint8_t *)s - LFO_OFFSET + J3_PTR_OFFSET);     /* (there: f is in it) */
    if (!f->lent)                                    /* (revmod.c's are lfo.c's as long as they are read) */
        for (uint32_t a = (act | act >> 1) & 0x55555555u; a; a &= a - 1u) {
            unsigned p2 = (unsigned)__builtin_ctz(a);
            fxs_lfo_gone(j, s, p2 >> 1, act >> p2 & 3u);
            if (*(volatile uint32_t *)&s->active >> p2 & 3u)
                break;                                  /* one is enough: lfo.c runs */
        }
    return *(volatile uint32_t *)&s->active;
}

/* the LFOs of the pads that rest, in the block of any task's state: ours alone, or with lfo.c's */
static void lfos_quiet(const uint8_t *engine, struct pf *f)
{
    uint8_t *m = master_block_b2();
    const uint32_t ours = f->lfos;
    if (!m || !ours)
        return;
    struct lfo_state *s = (struct lfo_state *)(m + LFO_OFFSET);
    if (s->magic != LFO_MAGIC)
        return;
    uint32_t act = *(volatile uint32_t *)&s->active;
    if (act && !(act & ~ours) && !(s->scan & 63u))      /* set by us, in use till now: whose else are they? (looked at now
                                                           and then: lfo.c's go the same way) */
        act = lfos_whose(f, s, act);
    if (act)
        s->active |= ours;
    else
        lfo_run(engine, f, s, ours);
}

/* pad p rests and reads the LFOs `now` (read `f->lfos` so far). Read no more: their values stay where they are. New ones: lfo.c's
   until lfos_quiet has seen that nothing else reads them (a route of the pad's, a send) */
static __attribute__((noinline)) void rest_lfos(struct pf *f, unsigned p, uint32_t now)
{
    uint8_t *m = master_block_b2();
    const unsigned at = p * 2u;
    const uint32_t had = f->lfos >> at & 3u;
    if (!m)
        return;
    struct lfo_state *s = (struct lfo_state *)(m + LFO_OFFSET);
    if (!now)
        lfo_now(s, p);
    s->active |= (now & ~had) << at;
    f->lfos = (f->lfos & ~(3u << at)) | now << at;
}

/* Something else is about to read an LFO 2 / 3 that may only be run here: a slot on another of a pad's settings (seqsrc.c, the
   message as it comes), a send (fxsend.c). After the tick: the values of this block, now; from the next one on they are lfo.c's
   (lfos_quiet) for as long as that slot is there */
void pdfx_lfo_use(const uint8_t *j)
{
    struct pf *f = pf_state(j);
    uint8_t *m = master_block_b2();
    if (!f || !f->lfos || !m)
        return;
    struct lfo_state *s = (struct lfo_state *)(m + LFO_OFFSET);
    for (uint32_t a = (f->lfos | f->lfos >> 1) & 0x55555555u; a; a &= a - 1u)
        lfo_now(s, (unsigned)__builtin_ctz(a) >> 1);
    s->active |= f->lfos;
}

/* a block with no pad in use, slots waiting (PF_WATCH) */
void pdfx_quiet(const uint8_t *engine, struct pf *f)
{
    unsigned a = f->late;
    const uint8_t *P0 = a ? pad0_of(engine) : 0;
    for (; a && P0; a &= a - 1u) {
        const unsigned p = (unsigned)__builtin_ctz(a);
        const uint8_t *B = part_of(P0, p);
        if (B[0x29] || *(const uint32_t *)(B + CELL_A + 0x6c))
            latch(B, &f->p[p]);
    }
    if (f->lfos)
        lfos_quiet(engine, f);
}

/* pad p is in use again: its sources as they would be had it been all along */
static void again(struct pf *f, uint8_t *m, unsigned p)
{
    struct lfo_state *s = (struct lfo_state *)(m + LFO_OFFSET);
    if (m && f->lfos >> (p * 2u) & 3u)
        lfo_now(s, p);
    f->lfos &= ~(3u << (p * 2u));
    f->rests &= (uint16_t)~(1u << p);
    f->late &= (uint16_t)~(1u << p);
    if (f->p[p].seqs)
        seqsrc_rest(f, j3_block_b2(), p, 1);
}

void pdfx_tick(const uint8_t *engine, struct pf *f)
{
    unsigned go = f->modp | __atomic_load_n(&f->req, __ATOMIC_ACQUIRE);
    if (!go)
        return;
    const uint8_t *P0 = pad0_of(engine);
    if (!P0) {
        lfos_quiet(engine, f);
        return;
    }
    const unsigned use = f->used | f->snd.have;
    for (; go; go &= go - 1u) {
        unsigned p = (unsigned)__builtin_ctz(go);
        const uint8_t *B = part_of(P0, p);
        struct pf_pad *d = &f->p[p];
        if (use & f->rests & 1u << p)
            again(f, master_block_b2(), p);
        if ((f->req >> p & 1u) || (!bound_to(d, B) && !(d->nmail & PF_BUSY))) {     /* new slots, or the pad's mode changed
                                                                                       its part */
            bind(engine, B, f, p);
            __atomic_fetch_and(&f->req, (uint16_t)~(1u << p), __ATOMIC_SEQ_CST);
        }
        if (!(use >> p & 1u)) {                         /* bound, and no more */
            const unsigned bit = 1u << p;
            f->rests |= bit;
            if (d->lfos != (f->lfos >> (p * 2u) & 3u))
                rest_lfos(f, p, d->lfos);
            f->late = (uint16_t)(d->need & (NEED_B - 1u) ? f->late | bit : f->late & ~bit);
            if (d->need & (NEED_B - 1u))
                latch(B, d);
            if (d->seqs)
                seqsrc_rest(f, j3_block_b2(), p, 0);
            continue;
        }
        if (d->need & (NEED_B - 1u))
            latch(B, d);
        if (d->lfos) {                                  /* lfo.c works them out while a slot reads them */
            uint8_t *m = master_block_b2();
            if (m)
                ((struct lfo_state *)(m + LFO_OFFSET))->active |= (uint32_t)d->lfos << (p * 2u);
        }
        sum(d);
    }
    if (f->lfos)
        lfos_quiet(engine, f);
}

/* the sound part, before it reads pad p's val[], once a block: the tick above runs before this block's notes start, so a
   setting with VEL, KEY, LFO 1 or ENV on it is worked out again here: a note has its own from its first block, as on
   Main's knobs. No such slot: nothing. The pad's part changed since the tick: the next one binds first */
void pdfx_note(const uint8_t *engine, struct pf *f, unsigned p)
{
    struct pf_pad *d = &f->p[p];
    if (!(d->need & (NEED_B - 1u)))
        return;
    const uint8_t *P0 = pad0_of(engine), *B;
    if (!P0 || !bound_to(d, B = part_of(P0, p)))
        return;
    latch(B, d);
    sum(d);
}
