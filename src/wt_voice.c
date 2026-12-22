/*
 * The Wavetable and Oscillator pad modes inside the engine: which pad is one, its fake source, its voices, which tables
 * to draw.
 * Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, leaf code: it calls nothing outside bank 2 (stock's helpers
 * it needs are a few memory writes, done here exactly as stock's own do them). Bank 1 (wavetable.c, through
 * wavetable_b2.c) reaches it only with bank 2 live. Research topics E / S / R (emulated on the stock image, then verified):
 *
 * A VOICE WITH NO SAMPLE. Voice start (FUN_08058548) looks up the pad's sample (FUN_08055054, hooked: wavetable_b2.c
 * wt_find_b2); for a Wavetable pad it gets this fake source instead: 0x34 bytes in SDRAM (stock writes +0x1c at every note start),
 * a stream object of ours at +0x20 (wavetable_b2.c: stock calls it at every note start of such a voice) that answers
 * "ready, 0x10000000 frames long, 6000 Hz, 2 channels, reads as silence", handle 0x240 (every consumer skips >= 0x240).
 * At 6000 Hz the voice's rate is 0.125 at the root note, and the true frequency is the root's x rate x 8. Two stops in
 * stock's rate would hold a note flat: the class-A render clamps the rate at 8.0 (0x080570b6: 6 octaves over the root),
 * and voice start's 2^(semitones / 12) table ends 10 octaves from the root (FUN_0805f6b8). The reader takes the rate
 * stock hands it while neither stopped it, and past a stop computes it again as stock would have (true_rate), so every
 * note 1..127 at every Root Note and Pitch plays its own frequency (a Root Note of C1 no longer holds C7 and up at C7).
 * The source's rate itself stays 6000 Hz: nothing stock does with it (the render's steps, a legato note's rate) moves.
 * THE READER. Every block the class-A reader call comes here for these voices (wavetable.c, through filter.c). Stock's
 * caller then adds n x rate to the position and checks it against the end / loop points, and on a pad whose Length was
 * ever set the end is Start + Length (pad + 0x5c0 cleared, 0x0805add4): the voice would be released in its first
 * block. So the position is pinned (-0x10000, which stays under every end, loop and crossfade point stock computes, and
 * keeps the playhead at 0) and its fraction zeroed, every block. The rate the S950 machine modes read (voice + 0x108)
 * is zeroed too: they would take a Wavetable voice for one their reader ran at 1/8 rate. The output is written into the
 * voice buffer as FUN_0804da0c hands it out (L and R float arrays, stereo, not silent, the whole length).
 * A VOICE'S STATE lives in a slot of its own (the voices are one pool of 32 x 0x540, pad + 0x24), new when the voice's
 * start stamp (voice + 8) changes: the pad's settings are read then, once a note, and the slot is marked with the
 * engine that plays it (its magic). A note keeps its engine and settings for its life (a mode change under it reads
 * nothing of the other engine's), and a slot whose magic is neither starts a note afresh.
 * OSCILLATOR OR WAVETABLE. One rule everywhere (here, chopmode.c, chopmode_b2.c): P_OSC != 0 is an Oscillator pad, and
 * only then; P_WT counts only on a pad that is not (wt_pad_table says -1 then, so no table is drawn for it). Here it is
 * wt_pad_osc, which also reads an Oscillator note's settings: the screens' picture of its shape (padshape.c) takes the
 * very same, so a pad's picture is always the note it plays.
 * A NOTE'S END. A timed Decay ends the note at its end (1 = fw_env_kill, filter.c). Hold has no end of its own, and
 * stock's envelope gives it one only in Gate and Toggle (the key's / second press's Release; class A ignores the release
 * in Trigger: research 12-21). So a Hold note that has ever seen the pad's Launch Mode (pad + 0x11c: 1 Trigger, 2 Gate,
 * 3 Toggle, 0 before 0x93 arrives) other than Gate or Toggle - checked every block, and it sticks - fades out over 20 ms
 * and ends at 60 s (or 20 ms after that, if it has run longer); a note only ever in Gate / Toggle sounds until released,
 * past 60 s too. Any note whose envelope sits in Sustain at level 0 (voice + 0x2c = 3, its level voice + 0x44 / 0x48 =
 * 0, the pad's Sustain pad + 0x384 = 0) is silent for good: it ends there, its voice and CPU free.
 * THE CPU GUARD. An Oscillator note can cost ~1,600 instructions a sample (osc.h), a Wavetable note with Detune ~200; a
 * few heavy ones at once would overload the audio task. Each block every Oscillator and Wavetable voice is charged
 * against one budget for all of them (OSC_BUDGET, ~35 % of the CPU): an Oscillator voice its estimate (osc_cost), a
 * Wavetable voice by its oscillators, WT_COST (Unison 3), WT_COST_5 / WT_COST_7 (Unison 5 / 7), WT_COST_LITE without its
 * Detune sides, and each of them VOICE_COST for the work done on it
 * outside the engine's render (stock's envelope, post-process and mix; this reader's). An Oscillator note that does not
 * fit plays LITE (its centre oscillator and sub: no unison sides, no sync, no FM) for the rest of its life - never
 * silence. A new note fits only if what every voice of ours in the block before cost (lite ones and Wavetable ones too)
 * leaves it room, so the notes already sounding keep their sound, whichever pad the engine renders first; a full note
 * is made lite if the full Oscillator notes' share passes the budget (an LFO, a bend raising its pitch), or, one a
 * block, while the block before went over OSC_CEIL (40 %: lite notes piling up under full ones, or Wavetable notes
 * filling it), so the total comes back under it - or down to what the rest costs if that alone is more (the floor, as
 * the guard never silences: 32 heavy notes at C7..C8 measure up to ~2,900 instructions a sample, test_oscvoice.py). A
 * Wavetable note decides once, in its first block: with Detune it plays its Unison if the Wavetable notes alone (those
 * of the block before and those begun in this one) stay under OSC_CEIL with it, else the most oscillators that do (7 ->
 * 5 -> 3), else LITE (its centre oscillator alone, at the note's level: Detune 0's sound) for its life - never silenced,
 * never cut; it is never thinned later. "The block
 * before" is the audio block just before (AUDIO_BLOCKS - 1): after a pause with no voice of ours it spent nothing.
 * Under the budget nothing is lite: every note plays as it would with no guard.
 * THE TABLES' MEMORY (research 12-20, emulated and verified). Each drawn table is a block of 162,816 B from the
 * firmware's own SDRAM heap (FUN_08044404 / FUN_08044470), taken when a pad first plays that table, so a project with no
 * Wavetable pad keeps all the SDRAM CYBERBOX leaves free after boot (1,013,936 B, emulated: JOEBOX 2's 1,065,200 less
 * the settings stores' room and CYBERBOX's block; a project load's tinyxml needs ~4.6 x its preset.xml of it). At most
 * 5 tables fit beside it (a 6th needs 248,872 B free). That heap is a stack: every block goes below the lowest live
 * one, space comes back only from the bottom up, it has no lock, and FUN_08044404 never returns 0 - out of room it
 * hangs. So:
 *  - only the GUI task takes and draws into blocks (wt_gui_step), each take tested against the room left (the gap
 *    between the heap and the permanent allocator, with a 64 KB margin for the small permanent allocations that still
 *    come later; a table's block only with room for its drawing scratch too) inside the RTOS critical section. A block
 *    stays with its slot once taken - another table reuses it before more is taken - until the blocks all go back
 *    (below): nothing else takes from the heap between file commands, so a block no pad plays any more costs no
 *    feature, only room for further tables;
 *  - the heap's only other user is the disk task's file commands (stock: only they reach tinyxml). Before one that
 *    uses the heap (load, Pack, Clean, settings load, Save As with its .als export) the disk task holds the GUI off
 *    (`hold`, against the GUI's `gui_in`: one core, two tasks of one priority, time-sliced), takes every block out of
 *    the cache, waits two audio blocks (the audio task looks a table up every block and keeps no pointer) and frees them
 *    all: the heap is empty again, as it is on JOEBOX 2 between commands. The settings save (~10 KB) only holds the GUI
 *    off; the margin covers it (and wt_rescue leaves the heap alone while it runs). The GUI draws the tables again
 *    afterwards, a part of a frame per GUI frame (~1 M instructions at most, wt_dsp.c);
 *  - should the permanent allocator still run into the heap (FUN_0804436c's crash branch, wavetable.c), every block that
 *    can safely go goes back at once instead of the hang (wt_rescue).
 * THE SCREENS that draw a table (padshape.c: the pad page's header, the Waveform screen) read it through wt_table_in /
 * wt_table_out, the GUI's own side of the same handshake (gui_in), so this file is the only one that knows its layout.
 */
#include <stdint.h>
#include "j3.h"
#include "osc.h"
#include "padshape.h"
#include "wt.h"
#include "wt_voice.h"
#include "wt_play.h"

#define APP_PADS 0x24020088u + 0x1840u /* the app's pad stores: + row x 0xf0 + col x 0x30 */
#define P_MODE 0x8b
#define P_MULTISAM 0xea
#define P_WT 0x18b
#define P_WT_POS 0x192
#define P_WT_SWEEP 0x193
#define P_WT_DECAY 0x163
#define P_WT_DETUNE 0x165
#define P_WT_UNISON 0x164 /* "Unison:" 0 (3 oscillators), 1 (5), 2 (7): a Wavetable note's with Detune (chopmode_b2.c) */
#define P_OSC 0x13d /* Oscillator: Shape (0 = not one), Width, Sub, Sync, FM, FM Ratio (chopmode.c) */
#define P_OSC_WIDTH 0x13e
#define P_OSC_SUB 0x13f
#define P_OSC_SYNC 0x140
#define P_OSC_FM 0x141
#define P_OSC_RATIO 0x142
#define PAD_ID 0x18       /* engine pad: its id, row << 8 | col */
#define PAD_VOICES 0x24   /* ... its voice pool */
#define PAD_LAUNCH 0x11c  /* ... Launch Mode, u8: 1 Trigger, 2 Gate, 3 Toggle (0x93 + 1; 0 until it arrives) */
#define PAD_SUSTAIN 0x384 /* ... the envelope's Sustain, float 0..1 */
#define PAD_ROOT 0x554    /* ... Root Note (0 = 60) */
#define PAD_PITCH 0x120   /* ... Pitch, milli-semitones (row 0x5c, -24,000..24,000) */
#define VOICE_SIZE 0x540
#define VOICE_STAMP 0x08
#define VOICE_RATE 0x18        /* the voice's rate at its note (voice start; a legato note's too), float */
#define VOICE_NOTE 0x20        /* ... its note, int (voice start; legato leaves it) */
#define VOICE_PMOD 0x288       /* ... Pitch's modulation (FUN_0806fb30's object: + 0x24 its sources, + 0x30 its sum) */
#define VOICE_STAGE 0x2c       /* the envelope (voice + 0x28): its stage, u8 (1 A, 2 D, 3 S, 4 R, 0 free) */
#define VOICE_LEVEL 0x44       /* ... its level, float, at the block's start; + 4 at its end (research 12-21, emulated) */
#define SLOT_MAGIC 0x56545733u /* "3WTV": a Wavetable note */
#define SLOT_OSC 0x4f435333u   /* "3SCO": an Oscillator note */
#define SR_FAKE 6000.0f
#define HOLD_END (60u * 48000u) /* a Hold note that has seen Trigger: 60 s */
#define HOLD_FADE 960u          /* ... faded out over its last 20 ms */
#define OSC_BUDGET (2800 * 128) /* instructions a 128-frame block for all Oscillator and Wavetable voices together \
                                   (osc_cost's unit): ~3,500 M7 cycles a sample, 35 % of 480 MHz at 48 kHz */
#define OSC_CEIL (3200 * 128)   /* ... and past this (40 %, lite notes piling up under full ones) a full note goes \
                                   lite, one a block, until the total is back under it */
#define VOICE_COST 40           /* instructions a sample on every voice of ours outside its render (measured       \
                                   under Unicorn, the real block: stock's envelope, post-process and mix ~27; this \
                                   reader's ~1, a Hold note's fade loop ~11 more in the block or two it runs) */
#define WT_COST 190             /* a Wavetable voice's render with its Detune sides (3 oscillators: ~178 measured  \
                                   before wt_render_set's own loops, ~122 / ~146 now with Sweep 0 / on: the charges \
                                   are kept, so the guard lets in what it did; test_wtrender.py) */
#define WT_COST_LITE 105        /* ... without them (Detune 0, or LITE: 1 oscillator, ~96 measured, ~44 / ~66 now) */
#define WT_COST_5 325           /* ... Unison 5 (~306 measured, ~209 / ~231 now; test_oscvoice.py holds each \
                                   count's render under its charge) */
#define WT_COST_7 420           /* ... Unison 7 (~398 measured, ~288 / ~311 now) */

struct wt_slot
{
    uint32_t magic, stamp; /* the engine (SLOT_MAGIC / SLOT_OSC) and the voice's start stamp: whose note */
    uint32_t stop;         /* Hold: the sample the note ends at (0 = no end: only Gate / Toggle seen) */
    uint8_t trig;          /* the pad's Launch Mode has been other than Gate / Toggle during this note */
    uint8_t lite;          /* the CPU guard: this note plays OSC_LITE (Wavetable: without its Detune sides) */
    int8_t table;          /* Wavetable: its table, */
    uint8_t detune;        /* ... its Detune */
    union
    {
        struct wt_voice w;
        struct osc_voice o;
    } v;
};
/* the CPU guard, this audio block's (AUDIO_BLOCKS): what its Oscillator and Wavetable voices so far cost (full and
   lite) and the full Oscillator ones' share of it, what the block before's cost in all, and whether that was over
   OSC_CEIL (one full note goes lite); the Wavetable voices' own: this block's so far, and the block before's plus the
   notes begun in this one (a new Wavetable note's room). Zeroed: nothing spent. */
struct wt_guard
{
    uint32_t block;
    int32_t used, full, prev, over;
    int32_t wt, wprev;
};
/* the handshake with the disk task, and the blocks on their way back to the heap */
struct wt_heap
{
    volatile uint8_t hold;   /* disk task: a file command that uses the heap is next: the GUI leaves the heap alone */
    volatile uint8_t gui_in; /* GUI task: inside its step (takes, draws, frees) */
    volatile uint8_t giving; /* disk task: blocks out of the cache, to be freed once the audio task has moved on */
    uint8_t gone_n;
    volatile uint8_t rescuing; /* wt_rescue at work (any task): the GUI leaves the heap alone */
    volatile uint8_t busy;     /* disk task: running a file command that uses the heap (wt_rescue leaves it alone) */
    volatile uint8_t touch;    /* GUI task, gui_in set: 1 inside wt_cache_step (it may write the scratch and the
                                  block it draws into), 2 a screen reading a drawn table; 0 neither */
    float *work;               /* the drawing scratch, while a table is being drawn (the lowest block then) */
    uint32_t since;            /* AUDIO_BLOCKS when the blocks were taken out */
    void *gone[WT_SLOTS + 1];
};
_Static_assert(sizeof(struct wt_slot) <= WTA_SLOT_BYTES, "a voice slot outgrew its room");
_Static_assert(sizeof(struct wt_cache) <= WTA_HEAP - WTA_CACHE, "the cache runs into the handshake");
_Static_assert(sizeof(struct wt_heap) <= WTA_SHAPE - WTA_HEAP, "the handshake runs into the header's state");
_Static_assert(__builtin_offsetof(struct wt_heap, hold) == 0, "seqclip_b2.c reads hold as WTA_HEAP's first byte");
_Static_assert(WTA_SHAPE + WTA_SHAPE_BYTES <= WTA_IDX && WTA_IDX + 4u <= WTA_SRC,
               "the header's state, the places of P_OSC / P_WT and the source overlap");
_Static_assert(WTA_SRC + 0x34u <= WTA_GUARD, "the source runs into the CPU guard");
_Static_assert(WTA_GUARD + sizeof(struct wt_guard) <= WTA_SLOTS, "the CPU guard runs into the voice slots");
_Static_assert(WTA_END == J3_WT_BYTES, "the voice slots and the block's room for them disagree");

/* the firmware's SDRAM allocators (research 12-20): the heap grows down from 0xC4000000, the permanent side up from
   0xC0000000; the room between them is HEAP_TOP - PERM_LOW, and FUN_08044404(n) takes round16(n) + 16 of it */
#define HEAP_TOP (*(volatile uint32_t *)0x24000088u)
#define PERM_LOW (*(volatile uint32_t *)0x2400008cu)
#define AUDIO_BLOCKS (*(volatile uint32_t *)0x2400a58cu) /* the engine's block count: +1 every audio block */
#define fw_halloc ((void *(*)(uint32_t))0x08044405u)     /* FUN_08044404: NEVER returns 0 - out of room it hangs */
#define fw_hfree ((void (*)(void *))0x08044471u)         /* FUN_08044470 */
#define fw_crit_in ((void (*)(void))0x08087fd9u)         /* vPortEnterCritical (a task, the scheduler running) */
#define fw_crit_out ((void (*)(void))0x08088025u)        /* vPortExitCritical */
#define HEAP_MARGIN 0x10000u                             /* left free after a take, for later permanent allocations */
#define WORK_BYTES (WT_WORK_FLOATS * 4u)
#define DMB() __asm__ volatile("dmb" ::: "memory")

/* A block of `bytes` from the heap if that leaves `extra` + HEAP_MARGIN free, else 0. The caller holds the RTOS critical
   section across the test, the take and storing it where wt_rescue finds it, so a permanent allocation in another task
   cannot come in between */
static void *take(uint32_t bytes, uint32_t extra)
{
    uint32_t top = HEAP_TOP, low = PERM_LOW, need = ((bytes + 15u) & ~15u) + 16u + extra + HEAP_MARGIN;
    return top > low && top - low >= need ? fw_halloc(bytes) : 0;
}

/* The scratch back to the heap (the caller in the critical section: wt_rescue may have taken it already) */
static void drop_work(struct wt_heap *h)
{
    if (h->work)
    {
        fw_hfree(h->work);
        h->work = 0;
    }
}

/* a pad's settings store from its engine id; 0 = not one of the 16 */
static const uint8_t *pad_store(uint32_t id)
{
    uint32_t row = (id >> 8) & 0xffu, col = id & 0xffu;
    return row < 4u && col < 4u ? (const uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u) : 0;
}

/* FUN_08093e9c's search, here: {u16 id, u16, s32 value} x count at *(store + 4); 0 when absent */
static int get(const uint8_t *store, unsigned id)
{
    const uint8_t *e = *(const uint8_t *const *)(store + 4);
    unsigned n = *(const uint16_t *)(store + 0xa);
    for (unsigned i = 0; e && i < n; i++, e += 8)
        if (*(const uint16_t *)e == id)
            return *(const int32_t *)(e + 4);
    return 0;
}

/* ids lo .. lo + k - 1 (k <= 8) in ONE walk of the store: each one's get (its first match, 0 when absent) */
static void get_run(const uint8_t *store, unsigned lo, unsigned k, int32_t *v)
{
    const uint8_t *e = *(const uint8_t *const *)(store + 4);
    unsigned n = *(const uint16_t *)(store + 0xa), want = (1u << k) - 1u;
    for (unsigned j = 0; j < k; j++)
        v[j] = 0;
    for (unsigned i = 0; e && i < n && want; i++, e += 8)
    {
        unsigned j = (unsigned)*(const uint16_t *)e - lo;
        if (j < k && (want >> j & 1u))
        {
            v[j] = *(const int32_t *)(e + 4);
            want &= ~(1u << j);
        }
    }
}

/* P_OSC (v[0]) and P_WT (v[1]) of a store, each exactly get()'s answer. Every pad is asked for both - each GUI frame
   (wt_gui_step), each voice start (wt_source), each Pads cell (chopmode_b2.c) - and both sit near the end of ~109
   entries, so where they sit is kept per kind of store (its type's low bit: 0x4c empty, 3 Sample) in the area's 4 bytes
   at WTA_IDX (ix). A read takes the places and checks the ids there against the store as it is NOW (its entries, its
   count): the values come from the store itself, so nothing kept is ever stale - a value set in place, a store copied
   over by another (count and type with it), another layout: a place that no longer holds its id is ONE walk for both
   (each one's first match), and the new places kept. Exact because no store holds an id twice (stock adds settings
   only in a type's defaults, which clear the store first, and no type lists an id twice: research F2 / F7,
   test_stores.py), so the id at a place is that id's only entry, the one get() finds. Two tasks may take the places at
   once (the audio task's voice start inside the GUI's): each byte is read once and checked, so a torn pair is a walk,
   never a wrong value. */
static void osc_wt(volatile uint8_t *ix, const uint8_t *store, int32_t *v)
{
    const uint8_t *e = *(const uint8_t *const *)(store + 4);
    unsigned n = e ? *(const uint16_t *)(store + 0xa) : 0u;
    ix += (store[8] & 1u) * 2u;
    unsigned a = ix[0], b = ix[1], want = 3u;
    if (a < n && b < n && *(const uint16_t *)(e + 8u * a) == P_OSC && *(const uint16_t *)(e + 8u * b) == P_WT)
    {
        v[0] = *(const int32_t *)(e + 8u * a + 4u);
        v[1] = *(const int32_t *)(e + 8u * b + 4u);
        return;
    }
    v[0] = v[1] = 0;
    for (unsigned i = 0; i < n && want; i++)
    {
        unsigned id = *(const uint16_t *)(e + 8u * i);
        if (id == P_OSC && (want & 1u))
        {
            v[0] = *(const int32_t *)(e + 8u * i + 4u);
            a = i;
            want &= ~1u;
        }
        else if (id == P_WT && (want & 2u))
        {
            v[1] = *(const int32_t *)(e + 8u * i + 4u);
            b = i;
            want &= ~2u;
        }
    }
    if (!want && a < 0xffu && b < 0xffu)
    {
        ix[0] = (uint8_t)a;
        ix[1] = (uint8_t)b;
    }
}

/* the area's places for chopmode_b2.c's rows, which have no area (0: none). The screens' reads (padshape.c:
   wt_pad_osc, wt_pad_table) walk as they did, the places untouched: they read the one pad a screen shows (any store,
   even one with a row twice: test_wtshape.py), not 16 pads a frame */
static volatile uint8_t *ix_of(void)
{
    uint8_t *j = j3_block_b2();
    return j ? j + J3_WT + WTA_IDX : 0;
}

/* a plain Sample pad (not Multisample): the only kind that can be either mode. Asked only of a pad with an Oscillator's
   Shape or a table's Wave (store not 0) */
static int plain(const uint8_t *store)
{
    return get(store, P_MODE) == 0 && !get(store, P_MULTISAM);
}

/* the table a pad plays (0..19), or -1: not a Wavetable pad (an Oscillator pad never is: P_OSC wins). Also padshape.c's
   test, so a screen draws a shape exactly for the pads the engine plays as Wavetable pads. ix 0 (the screens): its Wave
   first, P_OSC only if that is a table, as before */
static inline __attribute__((always_inline)) int pad_table(volatile uint8_t *ix, const uint8_t *store)
{
    int32_t v[2];
    if (!store)
        return -1;
    if (ix)
        osc_wt(ix, store, v);
    else
        v[1] = get(store, P_WT);
    if (v[1] < 1 || v[1] > WT_TABLES || (ix ? v[0] : get(store, P_OSC)) || !plain(store))
        return -1;
    return v[1] - 1;
}

int wt_pad_table(const uint8_t *store)
{
    return pad_table(0, store);
}

static unsigned clip(int v, int hi)
{
    return v < 0 ? 0u : v > hi ? (unsigned)hi
                               : (unsigned)v;
}

/* An Oscillator pad: its Shape's setting (anything but 0), else 0. FIRST, always: it wins over P_WT. p (not 0): on an
   Oscillator pad, a note's settings from its rows, as the engine starts every note with them (the rows' per mille ->
   %, the Sync list index -> its ratio x 10, each clipped to its range); detune, r0 and seed 0, for the caller. THE one
   reading of the rows: the engine's note start (wt_voice_read) and the screens' picture (padshape.c) both take it. */
static inline __attribute__((always_inline)) int pad_osc(volatile uint8_t *ix, const uint8_t *store,
                                                         struct osc_params *p)
{
    int32_t v[2];
    if (!store)
        return 0;
    if (ix)
        osc_wt(ix, store, v);
    int shape = ix ? v[0] : get(store, P_OSC);
    if (!shape || !plain(store))
        return 0;
    if (p)
    {
        int32_t v[5]; /* Width, Sub, Sync, FM, FM Ratio: one walk */
        get_run(store, P_OSC_WIDTH, 5, v);
        p->shape = (uint8_t)clip(shape, 255);
        p->width = (uint8_t)clip(v[0], 95);
        p->sub = (uint8_t)((clip(v[1], 1000) + 5u) / 10u);
        p->sync = (uint8_t)OSC_SYNC_X10(clip(v[2], OSC_SYNC_STEPS - 1));
        p->fm = (uint8_t)((clip(v[3], 1000) + 5u) / 10u);
        p->fm_ratio = (uint8_t)clip(v[4], OSC_FM_RATIOS - 1);
        p->detune = 0;
        p->r0 = 0;
        p->seed = 0;
    }
    return shape;
}
_Static_assert(P_OSC_SUB == P_OSC_WIDTH + 1 && P_OSC_SYNC == P_OSC_WIDTH + 2 && P_OSC_FM == P_OSC_WIDTH + 3 &&
                   P_OSC_RATIO == P_OSC_WIDTH + 4,
               "wt_pad_osc reads the Oscillator's rows as one run of ids");

int wt_pad_osc(const uint8_t *store, struct osc_params *p)
{
    return pad_osc(0, store, p);
}

/* wt_voice_read's new note: both answers from the kept places, out of line so its frame (on the audio task's deepest
   path, the engines under it) stays as it was */
static __attribute__((noinline)) int pad_kind(volatile uint8_t *ix, const uint8_t *store, struct osc_params *p, int *t)
{
    *t = pad_table(ix, store);
    return pad_osc(ix, store, p);
}

/* chopmode_b2.c sel() (wt.h): stock's two searches' answer; P_MODE read only when the setting is not 0 */
int wt_pad_sel(const void *store, int id)
{
    const uint8_t *st = (const uint8_t *)store;
    int32_t v[2];
    volatile uint8_t *ix;
    if (!st)
        return 0;
    if ((id == P_OSC || id == P_WT) && (ix = ix_of()) != 0)
    {
        osc_wt(ix, st, v);
        v[0] = id == P_OSC ? v[0] : v[1];
    }
    else
        v[0] = get(st, (unsigned)id);
    return v[0] && get(st, P_MODE) == 0 ? v[0] : 0;
}

/* An Oscillator pad (P_OSC != 0) or a Wavetable pad (P_WT 1..20, P_OSC 0), each only a plain Sample pad: wt_pad_osc's
   and wt_pad_table's own answers, from one read of the two (no pad: neither) */
void *wt_source(uint8_t *area, uint32_t pad_id, const void *stream)
{
    const uint8_t *st = pad_store(pad_id);
    int32_t v[2];
    if (!st)
        return 0;
    osc_wt(area + WTA_IDX, st, v);
    if ((!v[0] && (v[1] < 1 || v[1] > WT_TABLES)) || !plain(st))
        return 0;
    uint32_t *s = (uint32_t *)(area + WTA_SRC);
    if (s[8] != (uint32_t)stream)
    { /* first use this boot: stock's ctor layout (FUN_080635d8) */
        for (int i = 0; i < 13; i++)
            s[i] = 0;
        s[0] = 0x080d0880u; /* stock's source vtable (its destructors: never called on this) */
        s[4] = 0x10000000u; /* the in-RAM length (read only without a stream) */
        s[6] = 60;          /* the zone root (MultiSam only, off here) */
        s[9] = 0x240u;      /* the handle every consumer skips */
        __asm__ volatile("" ::: "memory");
        s[8] = (uint32_t)stream;
    }
    return s;
}

static float root_hz(int root) /* 261.6 Hz x 2^((root - 60) / 12) */
{
    float f = 261.6256f;
    for (; root >= 72; root -= 12)
        f *= 2.0f;
    for (; root < 60; root += 12)
        f *= 0.5f;
    static const float semi[12] = {1.0f, 1.0594631f, 1.1224620f, 1.1892071f, 1.2599210f, 1.3348399f, 1.4142136f,
                                   1.4983071f, 1.5874011f, 1.6817928f, 1.7817974f, 1.8877486f};
    return f * semi[root - 60];
}

/* stock's 2^(n / 12) (FUN_0805f6b8, voice start's) and 2^x (FUN_0805f728, the render's): one table, +-10 octaves */
#define fw_semis ((float (*)(int))0x0805f6b9u)
#define fw_octs ((float (*)(float))0x0805f729u)

/* The rate the class-A render would hand this block's reader without its two stops (see the top): its own `a` (the
   rate's size) while neither stopped it - so every note that played right plays bit for bit as before - else computed
   again as stock computes it, with stock's own tables, past the stop: voice start's rate at the note, or past 120
   semitones from the root 2^(d / 12) through the table's 10-octave end (exact: x 1024), times 2^(Pitch / 12 + its
   modulation) - the render's own sum (0x08057092..0x080570ba), the modulation as its FUN_0806fb30 left it this block
   (+ 0x30; 0 with no source). A legato note (voice start's 0x08058624: a new rate, the old note) past 120 semitones
   keeps stock's stopped rate there. Nothing stock reads changes: the source says SR_FAKE as ever, the render's steps
   are its own. */
static __attribute__((noinline)) float rate_past(const uint8_t *pad, const uint8_t *voice, int d)
{
    float r = *(const float *)(voice + VOICE_RATE);
    if ((d > 120 || d < -120) && r == fw_semis(d) * (SR_FAKE / 48000.0f)) /* voice start's, stopped at 10 octaves */
        r = fw_semis(d > 0 ? d - 120 : d + 120) * (d > 0 ? 1024.0f : 1.0f / 1024.0f) * (SR_FAKE / 48000.0f);
    const uint8_t *m = voice + VOICE_PMOD;
    float mod = *(const int32_t *)(m + 0x24) ? *(const float *)(m + 0x30) : 0.0f;
    return r * fw_octs((float)*(const int32_t *)(pad + PAD_PITCH) / 1000.0f / 12.0f + mod);
}

static inline float true_rate(const uint8_t *pad, const uint8_t *voice, float a)
{
    int root = *(const int32_t *)(pad + PAD_ROOT), d = *(const int32_t *)(voice + VOICE_NOTE) - (root ? root : 60);
    return a != 8.0f && d <= 120 && d >= -120 ? a : rate_past(pad, voice, d); /* no stop reached: its rate as it is */
}

/* The CPU guard (see the top), this audio block's */
static struct wt_guard *guard_now(uint8_t *area)
{
    struct wt_guard *g = (struct wt_guard *)(area + WTA_GUARD);
    uint32_t b = AUDIO_BLOCKS;
    if (g->block != b)
    {                                  /* the block's first Oscillator or Wavetable voice */
        int last = b - g->block == 1u; /* the block before played voices of ours (else: a pause, 0) */
        g->prev = last ? g->used : 0;
        g->over = last && g->used > OSC_CEIL;
        g->wprev = last ? g->wt : 0;
        g->block = b;
        g->used = g->full = g->wt = 0;
    }
    return g;
}

/* The CPU guard: the Detune this block of a Wavetable note plays with - its own, or 0 once it is LITE. Charged by its
   oscillators: k sides each way (Unison 3: 1, 5: 2, 7: 3; 0 without Detune, or LITE) */
static unsigned wt_guard(uint8_t *area, struct wt_slot *s, int n)
{
    static const uint16_t cost_k[4] = {WT_COST_LITE + VOICE_COST, WT_COST + VOICE_COST, WT_COST_5 + VOICE_COST,
                                       WT_COST_7 + VOICE_COST};
    struct wt_guard *g = guard_now(area);
    int k = !s->detune || s->lite ? 0 : s->v.w.oscs == 7 ? 3 : s->v.w.oscs == 5 ? 2 : 1;
    int32_t cost = cost_k[k] * n;
    if (!s->v.w.t)
    { /* its first block: room among the Wavetable notes, with its sides? The most that fits: 7 -> 5 -> 3, then LITE */
        while (k && g->wprev + cost > OSC_CEIL)
            cost = cost_k[--k] * n;
        s->v.w.oscs = (uint8_t)(2 * k + 1); /* for the rest of the note */
        if (!k && s->detune)
            s->lite = 1;
        g->wprev += cost; /* (the notes begun after it in this block see it) */
    }
    g->wt += cost;
    g->used += cost;
    return k ? s->detune : 0u;
}

/* The CPU guard (see the top): OSC_LITE or 0 for this block of an Oscillator note */
static int guard(uint8_t *area, struct wt_slot *s, float cycles, int n)
{
    struct wt_guard *g = guard_now(area);
    if (!s->lite)
    {
        int32_t full = (int32_t)(osc_cost(&s->v.o, cycles, 0) + VOICE_COST) * n;
        /* a new note: room after the block before's, all of it; a sounding one: room among the full ones */
        if (!g->over && g->full + full <= OSC_BUDGET && (s->v.o.t || g->prev + full <= OSC_BUDGET))
        {
            g->full += full;
            g->used += full;
            return 0;
        }
        g->over = 0; /* one a block: the next block sees what that saved */
        s->lite = 1; /* for the rest of the note: no flapping between the two */
    }
    g->used += (int32_t)(osc_cost(&s->v.o, cycles, OSC_LITE) + VOICE_COST) * n;
    return OSC_LITE;
}

int wt_voice_read(uint8_t *area, float rate, const uint8_t *pad, uint8_t *voice, int n, int offset, uint8_t *out)
{
    *(int32_t *)(voice + 0x10) = -0x10000; /* the position, pinned (see above) */
    *(int32_t *)(voice + 0x14) = -1;
    *(float *)(voice + 0x1c) = 0.0f;
    voice[0x24] = 1;
    *(float *)(voice + 0x108) = 0.0f; /* "no reader ran" for the S950 machine modes */
    float *l = *(float **)(out + 8), *r = *(float **)(out + 0xc);
    *(uint32_t *)(out + 4) = *(const uint32_t *)out;
    *(uint16_t *)(out + 0x10) = 0x100; /* not silent, stereo: FUN_0804da0c's own two writes */
    l += offset;
    r += offset;
    uint32_t idx = (uint32_t)(voice - *(uint8_t *const *)(pad + PAD_VOICES)) / VOICE_SIZE;
    struct wt_slot *s = (struct wt_slot *)(area + WTA_SLOTS + idx * WTA_SLOT_BYTES);
    uint32_t stamp = *(const uint32_t *)(voice + VOICE_STAMP);
    int quiet = voice[VOICE_STAGE] == 3 && *(const float *)(voice + VOICE_LEVEL) == 0.0f &&
                *(const float *)(voice + VOICE_LEVEL + 4) == 0.0f && *(const float *)(pad + PAD_SUSTAIN) == 0.0f;
    /* in Sustain at 0: silent for good */
    if (idx >= WT_VOICES || quiet)
    {
        for (int i = 0; i < n; i++)
            l[i] = r[i] = 0.0f;
        return 1; /* not a voice of the pool, or nothing more to hear: end it */
    }
    if ((s->magic != SLOT_MAGIC && s->magic != SLOT_OSC) || s->stamp != stamp)
    { /* a new note on this voice: the
        pad's settings now */
        const uint8_t *st = pad_store(*(const uint32_t *)(pad + PAD_ID));
        struct osc_params p;
        int t, shape = pad_kind(area + WTA_IDX, st, &p, &t);
        if (!shape && t < 0)
        {
            for (int i = 0; i < n; i++)
                l[i] = r[i] = 0.0f;
            return 1;
        }
        unsigned decay = (unsigned)get(st, P_WT_DECAY), detune = clip(get(st, P_WT_DETUNE), 50);
        s->stop = 0;
        s->trig = 0;
        s->lite = 0;
        if (shape)
        {
            p.detune = (uint8_t)detune; /* the rest from the one reading of the rows (wt_pad_osc) */
            p.seed = stamp;
            osc_note_on(&s->v.o, &p, decay);
            s->magic = SLOT_OSC;
        }
        else
        {
            s->table = (int8_t)t;
            s->detune = (uint8_t)detune;
            wt_note_on(&s->v.w, decay, get(st, P_WT_POS), get(st, P_WT_SWEEP));
            unsigned u = (unsigned)get(st, P_WT_UNISON);
            s->v.w.oscs = (uint8_t)(u == 1 ? 5 : u == 2 ? 7 : 3); /* the row's 3 / 5 / 7 (anything else: 3) */
            s->magic = SLOT_MAGIC;
        }
        s->stamp = stamp;
    }
    wt_play_mark(area, *(const uint32_t *)(pad + PAD_ID)); /* sounding this block: the Pads screen lights its pad */
    int root = *(const int32_t *)(pad + PAD_ROOT);
    root = root ? root : 60;
    root = root < 0 ? 0 : root > 127 ? 127
                                     : root;
    float a = true_rate(pad, voice, rate < 0.0f ? -rate : rate);
    float cycles = a * (48000.0f / SR_FAKE) * root_hz(root) * (1.0f / 48000.0f);
    uint32_t t0, hold;
    int ended;
    if (s->magic == SLOT_OSC)
    {
        t0 = s->v.o.t;
        hold = s->v.o.dur == OSC_DUR_HOLD;
        ended = osc_render(&s->v.o, l, r, n, cycles, guard(area, s, cycles, n)); /* it writes l and r whole */
    }
    else
    {
        t0 = s->v.w.t;
        hold = s->v.w.dur == WT_DUR_HOLD;
        const struct wt_cache *c = (const struct wt_cache *)(area + WTA_CACHE);
        const int16_t *tab = wt_cache_get(c, s->table);
        int got = wt_render_set(&s->v.w, tab, l, r, n, cycles, wt_guard(area, s, n)); /* writes [0, got) */
        for (int i = tab && got > 0 ? got : 0; i < n; i++)
            l[i] = r[i] = 0.0f; /* the rest silence, as the zeroed buffer it once added into */
        ended = s->v.w.t >= s->v.w.dur;
    }
    uint8_t launch = pad[PAD_LAUNCH];
    if (launch != 2 && launch != 3)
        s->trig = 1; /* Trigger, or not set yet: stock will never release this note */
    if (hold && s->trig)
    {
        if (!s->stop)
        {
            uint32_t e = t0 + HOLD_FADE; /* (t0 <= 2^31 - 1: Hold's clock stops there) */
            s->stop = e < HOLD_END ? HOLD_END : e > 0x7fffffffu ? 0x7fffffffu
                                                                : e;
        }
        if (t0 >= s->stop || s->stop - t0 < (uint32_t)n + HOLD_FADE) /* else none of the block is in them */
        for (int i = 0; i < n; i++)
        { /* the last 20 ms: down to 0 */
            uint32_t t = t0 + (uint32_t)i, d = t < s->stop ? s->stop - t : 0u;
            if (d < HOLD_FADE)
            {
                float g = (float)d * (1.0f / HOLD_FADE);
                l[i] *= g;
                r[i] *= g;
            }
        }
        ended = t0 + (uint32_t)n >= s->stop;
    }
    return ended;
}

void wt_gui_step(uint8_t *area)
{
    struct wt_cache *c = (struct wt_cache *)(area + WTA_CACHE);
    struct wt_heap *h = (struct wt_heap *)(area + WTA_HEAP);
    h->gui_in = 1;
    DMB();
    if (!h->hold && !h->giving && !h->rescuing)
    { /* the disk task is not about to use the heap, nor giving blocks back,
         nor is a rescue taking them */
        uint32_t want = 0;
        for (uint32_t row = 0; row < 4; row++)
            for (uint32_t col = 0; col < 4; col++)
            {
                int t = pad_table(area + WTA_IDX, pad_store(row << 8 | col));
                if (t >= 0)
                    want |= 1u << t;
            }
        h->touch = 1; /* (before the scratch is read: wt_rescue, below) */
        DMB();
        int r = wt_cache_step(c, h->work, want); /* draws a part of a table: ~1 M instructions at most (wt_dsp.c) */
        DMB();
        h->touch = 0;
        if (r >= WT_STEP_BLOCK)
        { /* a slot needs a block: the scratch (the lowest block) goes back
             first, so the table goes where it was and the scratch below it */
            fw_crit_in();
            drop_work(h);
            c->base[r - WT_STEP_BLOCK] = (int16_t *)take(WT_TABLE_BYTES, WORK_BYTES + 16u); /* only with room for
                                                   the scratch as well: a block without it would sit there silent */
            fw_crit_out();
        }
        else if (r == WT_STEP_WORK)
        {
            fw_crit_in();
            h->work = (float *)take(WORK_BYTES, 0);
            if (h->work)
                h->work[0] = 0.0f; /* a new scratch: tag 0, no frame half drawn in it (wt.h) */
            fw_crit_out();
        }
        else if (r == WT_STEP_IDLE && h->work)
        { /* nothing left to draw: the scratch goes back */
            fw_crit_in();
            drop_work(h);
            fw_crit_out();
        }
    }
    DMB();
    h->gui_in = 0;
    wts_poll(area); /* wtshape.c: the pad page's header asks for a redraw when its wave
                       changed (it reads the table through wt_table_in, below) */
}

/* A screen's read of a drawn table (padshape.c; GUI task, never inside wt_gui_step - the two are in sequence on one
   task, so gui_in is free). gui_in set, then the lookup: what the disk task frees is safe from the read, because
    - wt_fileop frees (free_gone) only in a pass whose own gui_in test found 0, and only blocks take_out moved out of
      the cache before that test (in an earlier pass). A read that set gui_in before its lookup holds every later pass
      off (wt_fileop retries) until wt_table_out; a lookup after take_out finds nothing (0: the placeholder). take_out
      runs inside the critical section, and wt_cache_get reads base[] only after the table / frames test, so the
      lookup sees the slot either before take_out or after it, never half;
    - wt_rescue frees blocks only inside the critical section, where this task cannot run, and there it frees none of
      the cache's while `touch` is 2. Set (with gui_in) before the lookup: a rescue before that frees what it frees
      before the lookup, which then finds nothing of it; one after it sees 2 and leaves the cache alone (its `rescuing`
      also turns a read that begins meanwhile away). No window is left where a block is freed under the read.
   `hold` alone (a settings save) frees nothing, so it is no reason to stop reading. */
const int16_t *wt_table_in(uint8_t *area, int table)
{
    struct wt_heap *h = (struct wt_heap *)(area + WTA_HEAP);
    h->gui_in = 1;
    h->touch = 2;
    DMB();
    if (h->rescuing)
        return 0;
    return wt_cache_get((const struct wt_cache *)(area + WTA_CACHE), table);
}

void wt_table_out(uint8_t *area)
{
    struct wt_heap *h = (struct wt_heap *)(area + WTA_HEAP);
    DMB();
    h->touch = 0; /* (first: touch is 0 whenever gui_in is) */
    h->gui_in = 0;
}

/* Every block out of the cache: the audio task gets no table from the next lookup on (frames first, as everywhere).
   `done`: only the tables drawn whole, and not the scratch (wt_rescue, the GUI inside wt_cache_step) */
static int take_out(struct wt_cache *c, struct wt_heap *h, int done)
{
    int n = 0;
    for (int s = 0; s < WT_SLOTS; s++)
    {
        if (!c->base[s] || (done && c->frames[s] != WT_FRAMES))
            continue;
        c->frames[s] = 0;
        DMB();
        c->table[s] = -1;
        h->gone[n++] = c->base[s];
        c->base[s] = 0;
    }
    if (h->work && !done)
    {
        h->gone[n++] = h->work;
        h->work = 0;
    }
    h->gone_n = (uint8_t)n;
    return n;
}

/* Free the blocks taken out. In the critical section: wt_rescue (from the permanent allocator, in whatever task ran
   out) and the disk task's give-back must never both walk the same list, or a block would be freed twice */
static void free_gone(struct wt_heap *h)
{
    fw_crit_in();
    for (int i = 0; i < h->gone_n; i++)
        fw_hfree(h->gone[i]);
    h->gone_n = 0;
    h->giving = 0;
    fw_crit_out();
}

/* A command that uses the heap runs now: until the next pass its tinyxml may be anywhere in FUN_08044404 / FUN_08044470,
   which take no lock (FUN_08044404 moves the top before it links the block), so wt_rescue leaves the heap alone */
static int heap_cmd(struct wt_heap *h)
{
    h->busy = 1;
    DMB();
    return 0;
}

/* Stock's file commands that use the SDRAM heap (research 12-20: only these reach tinyxml): settings load 0x04, project
   load 0x22, Pack 0x23, Clean 0x24, and Save / Save As (0x20 / 0x21) when they also export the Ableton set (flag set;
   Save As always does). The settings save 0x05 (~10 KB) needs the GUI held off but not the tables back. */
int wt_fileop(uint8_t *area, uint8_t *mgr)
{
    struct wt_cache *c = (struct wt_cache *)(area + WTA_CACHE);
    struct wt_heap *h = (struct wt_heap *)(area + WTA_HEAP);
    h->busy = 0; /* the command the last pass let run has returned (one a pass) */
    uint32_t rd = *(volatile uint32_t *)(mgr + 0x120), wr = *(volatile uint32_t *)(mgr + 0x124);
    if (rd == wr)
    { /* nothing queued: the step would return at once (0x08092f6a) */
        if (!h->giving)
            h->hold = 0;
        return 1;
    }
    DMB();
    const volatile uint8_t *slot = mgr + 0x20u + (rd & 15u) * 16u; /* the command the step pops next: only this task
                                                                        moves the read index */
    unsigned cmd = slot[4], flag = slot[5];
    int give = cmd == 0x04 || cmd == 0x22 || cmd == 0x23 || cmd == 0x24 || ((cmd == 0x20 || cmd == 0x21) && flag);
    if (!give && cmd != 0x05)
    {
        if (!h->giving)
            h->hold = 0;
        return 0;
    }
    h->hold = 1;
    DMB();
    if (h->gui_in)
        return 1; /* the GUI is in its step: the next pass (it sees hold from now on) */
    /* THIS TEST COMES BEFORE free_gone IN EVERY PASS, and free_gone frees only what take_out moved out of the cache in
       an earlier pass: the screens' reads (wt_table_in) depend on it - a read that set gui_in before its lookup is
       never freed under, one after take_out finds nothing. */
    if (!give)
        return heap_cmd(h);
    if (!h->giving)
    {
        fw_crit_in();
        int n = take_out(c, h, 0);
        h->since = AUDIO_BLOCKS;
        h->giving = (uint8_t)(n != 0);
        fw_crit_out();
        return n ? 1 : heap_cmd(h); /* no block held: the heap is the command's already */
    }
    if (AUDIO_BLOCKS - h->since < 2u)
        return 1; /* the audio block in hand ends before its table goes */
    free_gone(h);
    return heap_cmd(h);
}

/* Another task of this one's priority runs (the GUI, for the disk task): PendSV, as FreeRTOS's portYIELD (0x080880d4).
   In a task of a higher priority, a critical section or with the scheduler held it changes nothing. */
static __attribute__((noinline)) void yield(void)
{
    *(volatile uint32_t *)0xe000ed04u = 1u << 28;
    __asm__ volatile("dsb\n\tisb" ::: "memory");
}
#define RESCUE_YIELDS 1000u
#define CUR_TCB (*(volatile uint32_t *)0x2401f2a8u)  /* FreeRTOS pxCurrentTCB (PendSV's, literal at 0x080880b0) */
#define DISK_TCB (*(volatile uint32_t *)0x24002e70u) /* the disk task's handle (pcmStreamer, main's third) */

/* FUN_0804436c's crash branch (wavetable.c): the permanent side ran into the heap. The blocks go back at once, all that
   can safely go:
    - none while the disk task runs a file command that uses the heap (`busy`), unless this is the disk task itself
      (then it is in no heap call: FUN_0804436c is not one, nor reached from one): it may be half way through
      FUN_08044404 / FUN_08044470, and freeing then would leave the heap's top or list wrong under it (its blocks lie
      below the tables then anyway, so freeing those would make no room). The hang, as stock;
    - with the GUI in its step or reading a table (gui_in), it is first let finish - a step draws ~1 M instructions at
      most (wt_dsp.c), a read is a few thousand - by yielding to it (only a task of its priority can: the disk task);
      a GUI still in after RESCUE_YIELDS (this task outranks it) is not waited for, and then: inside wt_cache_step
      (touch 1) it may be writing the scratch and the block it draws into, so only the tables drawn whole go (no slot
      it draws into is one: wt_dsp.c draws a slot only after setting its count under WT_FRAMES, and draws nothing into a
      slot whose block has gone). The scratch is then the lowest block, so this makes no room: the hang it would be.
      Reading a drawn table (touch 2): none of the cache's go. Anywhere else in its step (touch 0) it writes no block
      before it looks at the cache again: all of them go, the scratch too;
    - the rest of the time, every block, and those already on their way back (wt_fileop).
   All of it in one critical section. A table read for one more audio block reads whatever is there, which only sounds;
   a hang is worse. */
void wt_rescue(uint8_t *area)
{
    struct wt_cache *c = (struct wt_cache *)(area + WTA_CACHE);
    struct wt_heap *h = (struct wt_heap *)(area + WTA_HEAP);
    h->rescuing = 1; /* first, as the disk task's hold: a GUI step that starts after this
                        sees it and leaves the blocks alone (the hand-shake of wt_fileop) */
    DMB();
    int mine = DISK_TCB && CUR_TCB == DISK_TCB; /* in the disk task, the only one that sets busy */
    for (unsigned n = 0; (mine || !h->busy) && h->gui_in && n < RESCUE_YIELDS; n++)
        yield();
    fw_crit_in();
    if (mine || !h->busy)
    {                  /* (busy read again in here: the disk task cannot set it now) */
        if (h->giving) /* a give-back under way in the disk task: its list, freed here */
            free_gone(h);
        if (h->touch != 2)
        {
            take_out(c, h, h->touch);
            free_gone(h);
        }
    }
    fw_crit_out();
    DMB();
    h->rescuing = 0;
}
