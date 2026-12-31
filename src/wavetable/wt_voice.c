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
 * past 60 s too. A note whose envelope sits in Sustain at level 0 (voice + 0x2c = 3, its level voice + 0x44 / 0x48 =
 * 0, the pad's Sustain pad + 0x384 = 0) while a pad, key or step holds it (Launch Mode Gate or Toggle, and never
 * anything else during the note, as the Hold rule counts it) is parked, as stock's sample voice goes on there: its
 * voice kept, silent, nothing rendered, its time running (a timed note still ends at its Decay, a Hold note as above);
 * Sustain raised again, it sounds again where it has got to (park). Under Trigger (nothing can hold it) such a note
 * ends there, as before 2.6: its voice and CPU free.
 * THE CPU GUARD. An Oscillator note can cost ~1,600 instructions a sample (osc.h), a Wavetable note with Detune ~200; a
 * few heavy ones at once would overload the audio task. Each block every Oscillator and Wavetable voice is charged
 * against one budget for all of them (OSC_BUDGET, ~35 % of the CPU): an Oscillator voice its estimate (osc_cost), a
 * Wavetable voice by its oscillators, WT_COST (Unison 3), WT_COST_5 / WT_COST_7 (Unison 5 / 7), WT_COST_LITE without its
 * Detune sides, and each of them VOICE_COST for the work done on it
 * outside the engine's render (stock's envelope, post-process and mix; this reader's), and FILT_COST while its filter
 * runs (nothing while it is bypassed: filter_dsp.c filt_runs). An Oscillator note that does not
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
#include "core/j3.h"
#include "osc/osc.h"
#include "pads/padshape.h"
#include "wavetable/wt.h"
#include "wavetable/wt_voice.h"
#include "wavetable/wt_play.h"
#include "files/saveload.h"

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
                                   before wt_render_set's own loops, ~113 / ~122 now with Sweep 0 / on: the charges \
                                   are kept, so the guard lets in what it did; test_wtrender.py) */
#define WT_COST_LITE 105        /* ... without them (Detune 0, or LITE: 1 oscillator, ~96 measured, ~38 / ~47 now) */
#define WT_COST_5 325           /* ... Unison 5 (~306 measured, ~195 / ~205 now; test_oscvoice.py holds each \
                                   count's render under its charge) */
#define WT_COST_7 420           /* ... Unison 7 (~398 measured, ~276 / ~282 now) */
#define FILT_COST 110           /* the voice's filter (filter_dsp.c), a sample, in every block it runs (bypassed: 0): \
                                   its two state-variable stages a channel and the drive, ~106 measured (~77 without \
                                   drive); a block it switches in costs more, once, and is charged the same: the     \
                                   charge is what the note keeps costing, which a new note is let in by */
#define VOICE_FILTER 0xa8       /* the voice's filter object (filter_thunk.S) */
int filt_runs(uint8_t *obj);    /* filter_dsp.c: 0 bypassed this block, 1 runs, 2 switches */

struct wt_slot
{
    uint32_t magic, stamp; /* the engine (SLOT_MAGIC / SLOT_OSC) and the voice's start stamp: whose note */
    uint32_t stop;         /* Hold: the sample the note ends at (0 = no end: only Gate / Toggle seen) */
    uint8_t trig;          /* the pad's Launch Mode has been other than Gate / Toggle during this note */
    uint8_t lite;          /* the CPU guard: this note plays OSC_LITE (Wavetable: without its Detune sides) */
    int8_t table;          /* Wavetable: its table, */
    uint8_t detune;        /* ... its Detune; an Oscillator note: the Root Note it started at */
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
    const int16_t *volatile msrc; /* fast memory (below): the heap block whose table the D2 copy holds, 0 none (the
                                     audio task reads it; the GUI task writes it, and take_out clears it) */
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

/* THE LIVE ROWS (2.6). A sounding Wavetable note follows its pad's Wave, Position, Sweep, Decay, Detune and Unison as
   they are turned (the Pos page, the Waveform screen's knobs), the way a sample voice follows Pitch; a note no row
   reaches renders exactly as before.
    - The disk task (live_scan, from wt_fileop, once an audio block: its own polling loop, not the GUI frame) mixes
      every Wavetable pad's six rows into one word (hash, through the places of chop_defaults' run of ids beside P_WT's
      kept place: a few loads a pad) and moves gen on when it changes. Each
      block a note compares its own copy of gen (struct wt_voice lv[]) with it: one load and a compare, nothing else
      while no row moves.
    - When they differ the note reads its pad's rows again (ONE walk, as at its start) and takes what changed:
      Position moves its place by the change, glided across the block; Sweep is its new travel over the (new) Decay
      from where it is; a new Decay keeps the note at the same point of its fade (its time scaled: the level goes on
      from where it is, the rest of the note stretched or shortened; from Hold the fade starts at full level; to Hold
      the level rises to full over one block); a new Detune or Unison is decided against the CPU guard as at a note's
      start (7 -> 5 -> 3 -> LITE); a new Wave plays as soon as the GUI has drawn it whole, the old one until then.
      Whatever would step the sound (a new table, the sides' level, the oscillator count, Hold's level) is a
      one-block crossfade from the note as it was to the note as it is, from the same phases (wt_render_xf).
    - THE TABLE A NOTE NEEDS: a note on a table not drawn yet plays its pad's last table drawn whole meanwhile (lr),
      and the GUI keeps that table in the cache (keep, the mask live_scan leaves it) while the new one draws (taken only with room, as every block: with
      none the old table goes as before), until two audio blocks after the new one is whole - every note of the pad
      has moved by then. The Root Note is the one a note started at (stock's voice start computes its rate with it),
      so a Root change never moves a sounding note; an Oscillator note keeps it in its slot's Detune byte (its own
      Detune is its engine's). */
struct wt_live
{
    uint32_t hash;   /* the Wavetable pads' rows, mixed, as live_scan (the disk task) last read them */
    uint8_t gen;     /* + 1 (mod 16) whenever hash changes */
    uint8_t noroom;  /* GUI: a table found no room for its block: no older table is kept for a pad meanwhile (until
                        every pad's table is whole) */
    uint8_t scan;    /* the audio block count's low byte at the last scan */
    uint8_t r0;
    uint32_t keep;   /* the tables kept for pads' notes: a bit each, the GUI's `want` takes them */
    uint8_t lr[16];  /* per pad (row x 4 + col): the table + 1 it last had drawn whole (0 none); 0x80: its current table
                        whole since lrs */
    uint8_t lrs[16]; /* ... the audio block count's low byte then */
    /* fast memory (GUI task alone, below): */
    uint8_t d2;      /* D2_UNTESTED, D2_OK (the SRAMs' clocks on, a copy compared equal), D2_BAD (the heap only) */
    uint8_t mt;      /* the table + 1 being copied or copied (0 none) */
    uint8_t ms;      /* ... from this slot */
    uint8_t mj;      /* the copy's next step (1 .. MJ_COPY + MJ_CHECK), 0 none, MJ_WAIT after a copy was dropped */
    uint8_t mw;      /* ... the audio block count's low byte then */
    uint8_t drew;    /* a GUI step drew a part of a table since a copy was last looked for */
};
_Static_assert(sizeof(struct wt_live) <= J3_BIGP - J3_WTLIVE, "j3.h gives the live rows J3_WTLIVE_BYTES, its last word to bigproj.c");
#define LIVE(area) ((struct wt_live *)((area) - J3_WT + J3_WTLIVE))
/* a Wavetable note's latch (struct wt_voice lv[]): Position (10 bits) and Unison (2: 0 = 3, 1 = 5, 2 = 7) as it last
   took them, its Root Note (7), the rows' gen it read (4) and a Wave waiting to be drawn (1).
   lv[0] = Position 0..7; lv[1] = Position 8..9, Unison << 2, Root 0..3 << 4; lv[2] = gen, wait << 4, Root 4..6 << 5 */
#define LV_POS(v) ((unsigned)(v)->lv[0] | ((unsigned)(v)->lv[1] & 3u) << 8)
#define LV_UNI(v) ((unsigned)(v)->lv[1] >> 2 & 3u)
#define LV_ROOT(v) ((int)((v)->lv[1] >> 4 | ((v)->lv[2] >> 5) << 4))
#define LV_GEN 15u
#define LV_WAIT 16u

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

/* FAST MEMORY (2.6). The audio task reads one drawn table from a copy in the D2 domain's SRAM1-3 (0x30000000, 288 KB
   contiguous, which stock never uses: no CPU access in any stage emulated, no 0x30xxxxxx literal in the image, no DMA
   address register ever pointed there; stock's MPU region 9, set at 0x0804414a, makes it write-back, no write-allocate,
   execute-never, as SDRAM's region 8) instead of its block in the SDRAM heap: the same int16 values, through the
   D-cache, from a RAM with no row to open. Nothing else changes: the heap blocks, the screens' reads (wt_table_in) and
   every hand-shake above stay as they were.
    - The copy: made by the GUI task, a step at a time, only in a step where wt_cache_step has nothing to draw: MJ_COPY
      steps of D2_CHUNK bytes copied with 64-bit loads and stores (each ECC word written whole before anything reads
      it), then MJ_CHECK steps comparing it with the block; any difference and the copy is never used (D2_BAD: the heap,
      as before, for the rest of the boot). The first copy this boot sets the SRAMs' clock enables (RCC_AHB2ENR
      SRAM1/2/3EN): stock's SystemInit (FUN_08077858, from the reset handler at 0x080403c4) already sets them at
      0x08077862 before any task runs, so on the unit this is redundant (it keeps the copy independent of that), and no
      task writes the register while one runs (stock's only other write, SDMMC2EN, is in a branch that never runs). Its
      check reads the SRAM itself (nothing of D2 was ever in the D-cache before it).
    - Its use: the audio task's lookup (table_get) returns the copy for the block msrc names, and only that block, only
      while it holds the table drawn whole (wt_cache_get found it). msrc is set once the check passed and the slot still
      holds that table whole; cleared (and the copy dropped) by take_out, and by the GUI step that finds the slot no
      longer holding that table whole (d2_drop): right after every wt_cache_step that did not return WT_STEP_IDLE (the
      only steps that can give the slot to another table: its count goes to 0 first and up by one frame a step at most,
      and no table is drawn anywhere else, so no other table is ever drawn whole in that block while msrc names it),
      and before every copy step. A step that returns WT_STEP_IDLE changed no slot, and with no copy step, wait or look
      due it runs nothing of this (the frame costs what it did before the copy existed). D2 is written again only
      MJ_GAP audio blocks after the copy was dropped. */
#define D2_BLOCK ((const int16_t *)0x30000000u)
#define RCC_AHB2ENR (*(volatile uint32_t *)0x580244dcu)
#define D2_CHUNK 0x2000u
#define MJ_COPY ((WT_TABLE_BYTES + D2_CHUNK - 1u) / D2_CHUNK)
#define MJ_CHECK MJ_COPY
#define MJ_WAIT 0xffu
#define MJ_GAP 2u
_Static_assert(WT_TABLE_BYTES <= 0x48000u && WT_TABLE_BYTES % 8u == 0 && WT_TABLES < 0xffu && MJ_COPY + MJ_CHECK < MJ_WAIT,
               "one table must fit SRAM1-3 in whole 64-bit words, the steps a byte");
enum { D2_UNTESTED, D2_OK, D2_BAD };

/* The audio task's lookup: the table drawn whole (wt_cache_get), read from its D2 copy when that is the one copied
   (three instructions more when it is not) */
static inline __attribute__((always_inline)) const int16_t *table_get(const struct wt_cache *c, const struct wt_heap *h, int t)
{
    const int16_t *tab = wt_cache_get(c, t);
    if (tab == h->msrc && tab)
        tab = D2_BLOCK;
    return tab;
}

/* After a GUI step's wt_cache_step that drew, took or asked for something, and before a copy step: the copy (made or in
   the making) dropped if its slot no longer holds that table whole */
static inline __attribute__((always_inline)) void d2_drop(const struct wt_cache *c, struct wt_heap *h, struct wt_live *L)
{
    unsigned mt = L->mt;
    if (mt && !(c->table[L->ms] + 1 == (int)mt && c->frames[L->ms] == WT_FRAMES && c->base[L->ms]))
    {
        h->msrc = 0;
        DMB();
        L->mt = 0;
        L->mj = MJ_WAIT;
        L->mw = (uint8_t)AUDIO_BLOCKS;
    }
}

/* One step of the copy (GUI task, wt_gui_step, wt_cache_step idle). `want`: the tables pads keep or use. */
static void d2_step(struct wt_cache *c, struct wt_heap *h, struct wt_live *L, uint32_t want)
{
    if (L->d2 == D2_BAD || !want)
        return;
    if (L->mj == MJ_WAIT)
    {
        if ((uint8_t)((uint8_t)AUDIO_BLOCKS - L->mw) < MJ_GAP)
            return;
        L->mj = 0;
    }
    if (!L->mj)
    { /* a wanted table drawn whole, not copied yet: the lowest slot's. Looked for only after a step that drew: the copy
         is the end of a table's drawing, and a GUI frame with nothing drawn since costs what it did */
        if (L->mt || !L->drew)
            return;
        L->drew = 0;
        int s = 0;
        while (s < WT_SLOTS && !(c->base[s] && c->frames[s] == WT_FRAMES && c->table[s] >= 0 && (want >> c->table[s] & 1u)))
            s++;
        if (s == WT_SLOTS)
            return;
        if (L->d2 == D2_UNTESTED)
        {
            RCC_AHB2ENR |= 0xe0000000u;
            (void)RCC_AHB2ENR;
            __asm__ volatile("dsb" ::: "memory");
        }
        L->ms = (uint8_t)s;
        L->mt = (uint8_t)(c->table[s] + 1);
        L->mj = 1;
    }
    unsigned k = L->mj - 1u, at = (k % MJ_COPY) * D2_CHUNK, end = at + D2_CHUNK;
    if (end > WT_TABLE_BYTES)
        end = WT_TABLE_BYTES;
    const volatile uint64_t *src = (const volatile uint64_t *)((const uint8_t *)c->base[L->ms] + at),
                            *stop = (const volatile uint64_t *)((const uint8_t *)c->base[L->ms] + end);
    volatile uint64_t *dst = (volatile uint64_t *)((uintptr_t)D2_BLOCK + at);
    uint32_t diff = 0;
    if (k < MJ_COPY)
    {
        wt_fr1_touch(); /* D2 written: FR1's copies of what it held stale first (wt_dsp.c) */
        while (src < stop)
            *dst++ = *src++;
    }
    else
    {
        __asm__ volatile("dsb" ::: "memory");
        while (src < stop)
        {
            uint64_t x = *src++ ^ *dst++;
            diff |= (uint32_t)(x >> 32) | (uint32_t)x;
        }
    }
    if (diff)
    {
        L->d2 = D2_BAD;
        L->mt = 0;
        L->mj = 0;
        return;
    }
    if (++L->mj > MJ_COPY + MJ_CHECK)
    {
        L->mj = 0;
        L->d2 = D2_OK;
        DMB();
        if (c->table[L->ms] + 1 == (int)L->mt && c->frames[L->ms] == WT_FRAMES && c->base[L->ms])
            h->msrc = c->base[L->ms]; /* the slot still holds it whole (d2_drop after every step that may change it) */
    }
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

/* FUN_08093e9c's search, here: {u16 id, u16, s32 value} x count at *(store + 4); 0 when absent. Five instructions an entry:
   a note's reads go past the settings a pad holds and does not use (padfx.c) for less than they cost before those came */
static int get(const uint8_t *store, unsigned id)
{
    const uint8_t *e = *(const uint8_t *const *)(store + 4);
    unsigned n = *(const uint16_t *)(store + 0xa), at;
    if (!e || !n)
        return 0;
    __asm__("1: ldrh  %0, [%1], #8\n\t"
            "cmp   %0, %3\n\t"
            "beq   2f\n\t"
            "subs  %2, %2, #1\n\t"
            "bne   1b\n"
            "2:"
            : "=&r"(at), "+r"(e), "+r"(n)
            : "r"(id), "m"(*(const uint32_t (*)[])e)
            : "cc");
    return n ? *(const int32_t *)(e - 4) : 0;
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

/* a new note's seven settings in ONE walk of its store, each exactly get()'s answer (its first match, 0 when absent):
   Decay, Unison, Detune (0x163..0x165), Pos, Sweep (0x192, 0x193), Mode and Multisample (plain()'s two) */
enum { N_DECAY, N_UNISON, N_DETUNE, N_POS, N_SWEEP, N_MODE, N_MULTI, N_ALL };
_Static_assert(P_WT_UNISON == P_WT_DECAY + 1 && P_WT_DETUNE == P_WT_DECAY + 2 && P_WT_SWEEP == P_WT_POS + 1,
               "get_note reads Decay / Unison / Detune and Pos / Sweep as runs of ids");
/* the seven as bits, by an id's low five: on to the next entry that may be one of them (five instructions for each other) */
#define N_BIT(id) (1u << (((id) - 1u) & 31u))
#define N_IDS (7u * N_BIT(P_WT_DECAY) | 3u * N_BIT(P_WT_POS) | N_BIT(P_MODE) | N_BIT(P_MULTISAM))
_Static_assert((P_WT_DECAY & 31u) < 30u && (P_WT_DECAY & 31u) && (P_WT_POS & 31u) < 31u && (P_WT_POS & 31u), "the two runs do not wrap");
static void get_note(const uint8_t *store, int32_t *v)
{
    const uint8_t *e = *(const uint8_t *const *)(store + 4);
    unsigned n = e ? *(const uint16_t *)(store + 0xa) : 0u, want = (1u << N_ALL) - 1u;
#pragma GCC unroll 7
    for (int j = 0; j < N_ALL; j++)
        v[j] = 0;
    for (; n; n--)
    {
        unsigned id, t, j;
        __asm__("1: ldrh  %0, [%1], #8\n\t"
                "rors  %2, %4, %0\n\t"
                "bmi   2f\n\t"
                "subs  %3, %3, #1\n\t"
                "bne   1b\n"
                "2:"
                : "=&r"(id), "+r"(e), "=&r"(t), "+r"(n)
                : "r"(N_IDS), "m"(*(const uint32_t (*)[])e)
                : "cc");
        if (!n)
            return;
        if (id - P_WT_DECAY < 3u)
            j = id - P_WT_DECAY;
        else if (id - P_WT_POS < 2u)
            j = N_POS + id - P_WT_POS;
        else if (id == P_MODE)
            j = N_MODE;
        else if (id == P_MULTISAM)
            j = N_MULTI;
        else
            continue;
        if (want >> j & 1u)
        {
            __asm__ volatile(""); /* a branch, not an IT block, around the load: Unicorn loses an IT block's state when
                                     a memory hook (the profilers' SDRAM counters) fires on a load inside it; the M7
                                     runs both alike */
            v[j] = *(const int32_t *)(e - 4);
            if (!(want &= ~(1u << j)))
                return;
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

/* plain() where osc_wt reads the store (the 16 pads a frame, a voice start): the two at the places a pad's defaults give
   them, else the walks. Exact as osc_wt is: no store holds an id twice. e, n: the store's entries and their count */
#define AT_MODE 8u
#define AT_MULTISAM 32u
static inline __attribute__((always_inline)) int plain_at(const uint8_t *store, const uint8_t *e, unsigned n)
{
    if (n > AT_MULTISAM && *(const uint16_t *)(e + 8u * AT_MODE) == P_MODE &&
        *(const uint16_t *)(e + 8u * AT_MULTISAM) == P_MULTISAM)
        return !(*(const uint32_t *)(e + 8u * AT_MODE + 4u) | *(const uint32_t *)(e + 8u * AT_MULTISAM + 4u));
    return plain(store);
}
static __attribute__((noinline)) int plain_ix(const uint8_t *store)
{
    const uint8_t *e = *(const uint8_t *const *)(store + 4);
    return plain_at(store, e, e ? *(const uint16_t *)(store + 0xa) : 0u);
}

/* the table a pad plays (0..19), or -1: not a Wavetable pad (an Oscillator pad never is: P_OSC wins). Also padshape.c's
   test, so a screen draws a shape exactly for the pads the engine plays as Wavetable pads. ix 0 (the screens): its Wave
   first, P_OSC only if that is a table, as before. pl: plain(store), already read (a note start), or -1: read it */
static inline __attribute__((always_inline)) int pad_table(volatile uint8_t *ix, const uint8_t *store, int pl)
{
    int32_t v[2];
    if (!store)
        return -1;
    if (ix)
        osc_wt(ix, store, v);
    else
        v[1] = get(store, P_WT);
    if (v[1] < 1 || v[1] > WT_TABLES || (ix ? v[0] : get(store, P_OSC)) ||
        !(pl < 0 ? ix ? plain_ix(store) : plain(store) : pl))
        return -1;
    return v[1] - 1;
}

int wt_pad_table(const uint8_t *store)
{
    return pad_table(0, store, -1);
}

_Static_assert(WTA_IDX % 2u == 0u && J3_WT % 2u == 0u, "the kept places are read two at a time");
/* pad_table(ix, store, -1) for the 16 pads a frame: osc_wt's look at the kept places here, no call, its Wave read first
   (most pads: 0); a store whose places do not hold the two ids: pad_table (osc_wt's walk). ids: IX_IDS, the two in one
   word, from outside the caller's loop; the places' one read is written out (gcc widens a volatile one a second time) */
#define IX_IDS (P_OSC | (uint32_t)P_WT << 16)
static inline __attribute__((always_inline)) int pad_table_ix(volatile uint8_t *ix, const uint8_t *store, uint32_t ids)
{
    const uint8_t *e = *(const uint8_t *const *)(store + 4);
    uint32_t k = *(const uint32_t *)(store + 8); /* its type, its count */
    uint32_t at;
    __asm__ volatile("ldrh %0, %1" : "=r"(at) : "m"(((const volatile uint16_t *)(volatile void *)ix)[k & 1u])); /* the two places
                                                                                                  (WTA_IDX is even) */
    unsigned n = e ? k >> 16 : 0u, a = at & 0xffu, b = at >> 8;
    if (a >= n || b >= n || (*(const uint16_t *)(e + 8u * a) | (uint32_t)*(const uint16_t *)(e + 8u * b) << 16) != ids)
        return n ? pad_table(ix, store, -1) : -1; /* (no settings at all: no Wave) */
    unsigned t = *(const uint32_t *)(e + 8u * b + 4u) - 1u;
    return t >= WT_TABLES || *(const int32_t *)(e + 8u * a + 4u) || !plain_at(store, e, n) ? -1 : (int)t;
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
                                                         struct osc_params *p, int pl)
{
    int32_t v[2];
    if (!store)
        return 0;
    if (ix)
        osc_wt(ix, store, v);
    int shape = ix ? v[0] : get(store, P_OSC);
    if (!shape || !(pl < 0 ? ix ? plain_ix(store) : plain(store) : pl))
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
    return pad_osc(0, store, p, -1);
}

/* wt_voice_read's new note on slot s: the pad's settings now - P_OSC / P_WT from the kept places, the seven others from
   ONE walk of its store (get_note: each the very value get() gave) - and the note started; 0: the pad is neither an
   Oscillator nor a Wavetable pad. Out of line so wt_voice_read's frame (on the audio task's deepest path, the engines
   under it) stays as it was. The Root Note is latched here (see THE LIVE ROWS), and a Wavetable note whose table is
   not drawn yet starts on its pad's last one drawn whole, waiting for it. */
static __attribute__((noinline)) int note_start(uint8_t *area, struct wt_slot *s, const uint8_t *pad, uint32_t stamp)
{
    struct osc_params p;
    int32_t w[N_ALL];
    uint32_t id = *(const uint32_t *)(pad + PAD_ID);
    const uint8_t *st = pad_store(id);
    if (!st)
        return 0;
    get_note(st, w);
    int pl = w[N_MODE] == 0 && !w[N_MULTI];
    int t = pad_table(area + WTA_IDX, st, pl), shape = pad_osc(area + WTA_IDX, st, &p, pl);
    if (!shape && t < 0)
        return 0;
    unsigned decay = (unsigned)w[N_DECAY], detune = clip(w[N_DETUNE], 50);
    int root = *(const int32_t *)(pad + PAD_ROOT);
    root = root ? root : 60;
    root = root < 0 ? 0 : root > 127 ? 127 : root;
    s->stop = 0;
    s->trig = 0;
    s->lite = 0;
    if (shape)
    {
        p.detune = (uint8_t)detune; /* the rest from the one reading of the rows (wt_pad_osc) */
        p.seed = stamp;
        osc_note_on(&s->v.o, &p, decay);
        s->detune = (uint8_t)root; /* (a Wavetable note's Detune: an Oscillator note's is its engine's) */
        s->magic = SLOT_OSC;
    }
    else
    {
        const struct wt_cache *c = (const struct wt_cache *)(area + WTA_CACHE);
        struct wt_live *L = LIVE(area);
        unsigned wait = 0, a = L->lr[(id >> 6 & 0xcu) | (id & 3u)] & 31u;
        if (!wt_cache_get(c, t) && a && wt_cache_get(c, (int)a - 1))
        {
            t = (int)a - 1; /* the pad's last table drawn whole, until its own is */
            wait = LV_WAIT;
        }
        s->table = (int8_t)t;
        s->detune = (uint8_t)detune;
        wt_levels_start(area - J3_WT + J3_WTMEMO); /* 2.7: where the render's levels are kept (wt_dsp.c) */
        wt_note_on(&s->v.w, decay, w[N_POS], w[N_SWEEP]);
        unsigned u = (unsigned)w[N_UNISON], pos = clip(w[N_POS], 1000);
        s->v.w.oscs = (uint8_t)(u == 1 ? 5 : u == 2 ? 7 : 3); /* the row's 3 / 5 / 7 (anything else: 3) */
        u = u == 1 ? 1u : u == 2 ? 2u : 0u;
        s->v.w.lv[0] = (uint8_t)pos;
        s->v.w.lv[1] = (uint8_t)(pos >> 8 | u << 2 | ((unsigned)root & 15u) << 4);
        s->v.w.lv[2] = (uint8_t)((L->gen & LV_GEN) | wait | ((unsigned)root >> 4) << 5);
        s->magic = SLOT_MAGIC;
    }
    s->stamp = stamp;
    return 1;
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
    if ((!v[0] && (v[1] < 1 || v[1] > WT_TABLES)) || !plain_ix(st))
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

static inline float true_rate(const uint8_t *pad, const uint8_t *voice, float a, int root)
{
    int d = *(const int32_t *)(voice + VOICE_NOTE) - root; /* the Root Note the note started at (latched) */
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
static const uint16_t cost_k[4] = {WT_COST_LITE + VOICE_COST, WT_COST + VOICE_COST, WT_COST_5 + VOICE_COST,
                                   WT_COST_7 + VOICE_COST};
static inline __attribute__((always_inline)) unsigned wt_guard(uint8_t *area, struct wt_slot *s, int n, int f)
{
    struct wt_guard *g = guard_now(area);
    int k = !s->detune || s->lite ? 0 : s->v.w.oscs == 7 ? 3 : s->v.w.oscs == 5 ? 2 : 1;
    int32_t cost = (cost_k[k] + f) * n;
    if (!s->v.w.t)
    { /* its first block: room among the Wavetable notes, with its sides? The most that fits: 7 -> 5 -> 3, then LITE */
        while (k && g->wprev + cost > OSC_CEIL)
            cost = (cost_k[--k] + f) * n;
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
static int guard(uint8_t *area, struct wt_slot *s, float cycles, int n, int f)
{
    struct wt_guard *g = guard_now(area);
    if (!s->lite)
    {
        int32_t full = (int32_t)(osc_cost(&s->v.o, cycles, 0) + VOICE_COST + f) * n;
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
    g->used += (int32_t)(osc_cost(&s->v.o, cycles, OSC_LITE) + VOICE_COST + f) * n;
    return OSC_LITE;
}

/* Zeros (+0.0) in n frames of both channels: sixteen frames a channel a step, one store each (d0-d7 all zero bits; the
   buffers are float arrays, word aligned as stock's own vldr / vstr on them need), then the rest one by one. */
static inline __attribute__((always_inline)) void zeros(float *l, float *r, int n)
{
    __asm__ volatile("subs %[n], %[n], #16\n\tblt 2f\n\t"
                     "vmov d0, %[z], %[z]\n\tvmov d1, %[z], %[z]\n\tvmov d2, %[z], %[z]\n\t"
                     "vmov d3, %[z], %[z]\n\tvmov d4, %[z], %[z]\n\tvmov d5, %[z], %[z]\n\t"
                     "vmov d6, %[z], %[z]\n\tvmov d7, %[z], %[z]\n"
                     "1:\n\tvstmia %[l]!, {d0-d7}\n\tvstmia %[r]!, {d0-d7}\n\t"
                     "subs %[n], %[n], #16\n\tbge 1b\n"
                     "2:\n\tadds %[n], %[n], #16\n\tble 4f\n"
                     "3:\n\tstr %[z], [%[l]], #4\n\tstr %[z], [%[r]], #4\n\t"
                     "subs %[n], %[n], #1\n\tbne 3b\n"
                     "4:"
                     : [l] "+r"(l), [r] "+r"(r), [n] "+r"(n)
                     : [z] "r"(0)
                     : "d0", "d1", "d2", "d3", "d4", "d5", "d6", "d7", "cc", "memory");
}

/* A held note whose envelope sits in Sustain at level 0 (see A NOTE'S END): parked, as stock's sample voice goes on
   there - silent, its time running (so a timed note still ends at its Decay, a Hold note at its envelope's release or
   Hold's end), nothing rendered and nothing charged; Sustain raised again, it sounds again where it has got to. *t0:
   its time at the block's start. 1 = it has ended. */
static __attribute__((noinline)) int park(struct wt_slot *s, float *l, float *r, int n, uint32_t *t0)
{
    zeros(l, r, n); /* a parked voice's every block (test_wtlive.py SUSTAIN 0's cost) */
    if (s->magic == SLOT_OSC)
    {
        struct osc_voice *o = &s->v.o;
        uint32_t left = o->t < o->dur ? o->dur - o->t : 0u, t = o->t + (left < (uint32_t)n ? left : (uint32_t)n);
        *t0 = o->t;
        o->t = o->dur == OSC_DUR_HOLD && t > 0x7fffffffu ? 0x7fffffffu : t; /* (osc_render's own clock) */
        return o->t >= o->dur;
    }
    *t0 = s->v.w.t;
    wt_render_set(&s->v.w, 0, l, r, n, 0.0f, 0); /* table 0: the time runs, nothing is written */
    return s->v.w.t >= s->v.w.dur;
}

/* the oscillators each way a Wavetable note renders (render's own rule) and its sides' level step (0 none) */
static unsigned sides(unsigned det, unsigned oscs)
{
    return !det ? 0u : oscs == 7 ? 3u : oscs == 5 ? 2u : 1u;
}

/* A Wavetable note's block when its pad's rows may have moved (see THE LIVE ROWS): they are taken, then the block is
   rendered as wt_voice_read renders it - or, when what changed would step the sound, as a one-block crossfade from the
   note as it was. Returns the note's time at the block's start. Out of line: wt_voice_read's frame stays as it was. */
static __attribute__((noinline)) uint32_t wt_live(uint8_t *area, struct wt_slot *s, const uint8_t *pad, float *l,
                                                  float *r, int n, float cycles, int f)
{
    struct wt_live *L = LIVE(area);
    struct wt_voice *v = &s->v.w, was = *v; /* the note as it sounded up to now */
    const struct wt_cache *c = (const struct wt_cache *)(area + WTA_CACHE);
    const uint8_t *st = pad_store(*(const uint32_t *)(pad + PAD_ID));
    int was_tab = s->table, xf = 0;
    uint8_t was_lite = s->lite, was_detune = s->detune, lv2 = v->lv[2];
    unsigned was_det = was_lite ? 0u : was_detune;
    int32_t decided = 0; /* what the Detune / Unison decision added to the guard's room */
    float glide = 0.0f;
    if ((lv2 ^ L->gen) & LV_GEN)
    {
        int32_t w[N_ALL];
        int t = -1;
        lv2 = (uint8_t)((lv2 & ~LV_GEN) | (L->gen & LV_GEN));
        if (st)
        {
            get_note(st, w);
            t = pad_table(area + WTA_IDX, st, w[N_MODE] == 0 && !w[N_MULTI]);
        }
        if (t >= 0)
        { /* still a Wavetable pad: its rows as note_start reads them */
            unsigned dk = (unsigned)w[N_DECAY], pos = clip(w[N_POS], 1000), det = clip(w[N_DETUNE], 50);
            unsigned u = (unsigned)w[N_UNISON] == 1u ? 1u : (unsigned)w[N_UNISON] == 2u ? 2u : 0u;
            int sweep = w[N_SWEEP] < -1000 ? -1000 : w[N_SWEEP] > 1000 ? 1000 : w[N_SWEEP];
            uint32_t span = wt_decay_ms(dk) * (WT_SR / 1000), dur = dk == WT_HOLD ? WT_DUR_HOLD : span;
            if (dur != v->dur)
            {
                if (dur == WT_DUR_HOLD)
                    xf = 1; /* Hold: its level goes up to full, over this block; its time the Hold clock */
                else
                { /* the same point of the fade (from Hold: its start); never back into the first 96 samples' fade-in */
                    uint32_t t2 = v->dur == WT_DUR_HOLD ? 0u : (uint32_t)((double)v->t * dur / v->dur);
                    v->t = t2 < 96u && v->t >= 96u ? 96u : t2;
                }
                v->dur = dur;
            }
            v->dpos = sweep * ((WT_FRAMES - 1) / 1000.0f) / (float)span; /* wt_note_on's own */
            if (pos != LV_POS(v))
            {
                glide = ((int)pos - (int)LV_POS(v)) * ((WT_FRAMES - 1) / 1000.0f);
                v->lv[0] = (uint8_t)pos;
                v->lv[1] = (uint8_t)((v->lv[1] & ~3u) | pos >> 8);
            }
            if (det != s->detune || u != LV_UNI(v))
            { /* decided as in a note's first block (wt_guard) */
                struct wt_guard *g = guard_now(area);
                int k = (int)sides(det, u == 1 ? 5u : u == 2 ? 7u : 3u);
                int32_t cost = (cost_k[k] + f) * n;
                while (k && g->wprev + cost > OSC_CEIL)
                    cost = (cost_k[--k] + f) * n;
                g->wprev += cost;
                decided = cost;
                v->oscs = (uint8_t)(2 * k + 1);
                s->lite = !k && det;
                s->detune = (uint8_t)det;
                v->lv[1] = (uint8_t)((v->lv[1] & ~0xcu) | u << 2);
                unsigned now = s->lite ? 0u : det;
                if (sides(was_det, was.oscs) != sides(now, v->oscs) || (was_det < 5u ? was_det : 5u) != (now < 5u ? now : 5u))
                    xf = 1; /* (only the sides' pitch moved: no step) */
            }
            if (t != s->table)
                lv2 |= LV_WAIT;
        }
    }
    if (lv2 & LV_WAIT)
    { /* a Wave not drawn yet: the note's table until it is */
        int t = st ? pad_table(area + WTA_IDX, st, 1) : -1;
        if (t < 0 || t == s->table)
            lv2 &= ~LV_WAIT;
        else if (wt_cache_get(c, t))
        {
            s->table = (int8_t)t;
            lv2 &= ~LV_WAIT;
            xf = 1;
        }
    }
    v->lv[2] = lv2;
    if (xf)
    { /* the crossfade renders the note twice this block: only with room among the Wavetable notes (the guard's),
         else everything waits a block - the note as it was, its generation not taken */
        struct wt_guard *g = guard_now(area);
        int32_t extra = (cost_k[sides(was_det, was.oscs)] + f) * n;
        if (g->wprev - decided + extra > OSC_CEIL)
        {
            g->wprev -= decided;
            *v = was;
            s->table = (int8_t)was_tab;
            s->lite = was_lite;
            s->detune = was_detune;
            xf = 0;
            glide = 0.0f;
        }
        else
        {
            g->wprev += extra;
            g->wt += extra;
            g->used += extra;
        }
    }
    uint32_t t0 = v->t;
    const struct wt_heap *h = (const struct wt_heap *)(area + WTA_HEAP);
    const int16_t *tab = table_get(c, h, s->table);
    unsigned det = wt_guard(area, s, n, f);
    if (!xf)
    {
        float dpos = v->dpos;
        v->dpos = dpos + glide / (float)n; /* a Position change: glided across the block */
        int got = wt_render_set(v, tab, l, r, n, cycles, det);
        v->dpos = dpos;
        for (int i = tab && got > 0 ? got : 0; i < n; i++)
            l[i] = r[i] = 0.0f;
    }
    else
    {
        zeros(l, r, n); /* both renders add into them */
        wt_render_xf(&was, table_get(c, h, was_tab), l, r, n, cycles, was_det, 0);
        v->pos += glide;
        wt_render_xf(v, tab, l, r, n, cycles, det, 1);
    }
    return t0;
}

/* wt_voice_read, a note in Sustain at level 0: 1 = nothing holds it (Launch Mode Trigger or not set yet, now or at any
   point of the note: s->trig, its own slot's only), so it ends; 0 = Gate / Toggle hold it, so it is parked */
static __attribute__((noinline)) int unheld(const uint8_t *pad, const struct wt_slot *s, uint32_t stamp)
{
    unsigned m = pad[PAD_LAUNCH];
    return (m != 2 && m != 3) || ((s->magic == SLOT_MAGIC || s->magic == SLOT_OSC) && s->stamp == stamp && s->trig);
}

/* Fast code (src/b2/itcm.list): the body runs from ITCM as wt_voice_read_fast. Bank 1 calls wt_voice_read by a BL,
   so this symbol stays in bank 2's flash and passes the call on with its arguments untouched: one tail call. */
static int wt_voice_read_fast(uint8_t *area, float rate, const uint8_t *pad, uint8_t *voice, int n, int offset, uint8_t *out)
    __attribute__((noipa));
int wt_voice_read(uint8_t *area, float rate, const uint8_t *pad, uint8_t *voice, int n, int offset, uint8_t *out)
{
    return wt_voice_read_fast(area, rate, pad, voice, n, offset, out);
}

static int wt_voice_read_fast(uint8_t *area, float rate, const uint8_t *pad, uint8_t *voice, int n, int offset, uint8_t *out)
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
    /* in Sustain at 0: parked (park) while something holds it, else it ends here as before 2.6 (nothing read, nothing
       marked; unheld out of line: the path of a note not in Sustain at 0 stays as it was) */
    if (idx >= WT_VOICES || (quiet && unheld(pad, s, stamp)))
    {
        for (int i = 0; i < n; i++)
            l[i] = r[i] = 0.0f;
        return 1; /* not a voice of the pool, or nothing holds it and nothing more to hear: end it */
    }
    if ((s->magic != SLOT_MAGIC && s->magic != SLOT_OSC) || s->stamp != stamp)
    { /* a new note on this voice: the pad's settings now */
        if (!note_start(area, s, pad, stamp))
        {
            for (int i = 0; i < n; i++)
                l[i] = r[i] = 0.0f;
            return 1;
        }
    }
    wt_play_mark(area, *(const uint32_t *)(pad + PAD_ID)); /* sounding this block: the Pads screen lights its pad */
    uint32_t t0, hold;
    int ended;
    if (quiet)
    {
        ended = park(s, l, r, n, &t0);
        hold = s->magic == SLOT_OSC ? s->v.o.dur == OSC_DUR_HOLD : s->v.w.dur == WT_DUR_HOLD;
        goto held;
    }
    int root = s->magic == SLOT_OSC ? s->detune : LV_ROOT(&s->v.w); /* the one it started at */
    float a = true_rate(pad, voice, rate < 0.0f ? -rate : rate, root);
    float cycles = a * (48000.0f / SR_FAKE) * root_hz(root) * (1.0f / 48000.0f);
    int f = filt_runs(voice + VOICE_FILTER) ? FILT_COST : 0; /* the CPU guard's charge for its filter */
    if (s->magic == SLOT_OSC)
    {
        t0 = s->v.o.t;
        hold = s->v.o.dur == OSC_DUR_HOLD;
        ended = osc_render(&s->v.o, l, r, n, cycles, guard(area, s, cycles, n, f)); /* it writes l and r whole */
    }
    else if ((s->v.w.lv[2] ^ LIVE(area)->gen) & (LV_GEN | LV_WAIT))
    { /* its pad's rows moved (or its Wave is waiting): wt_live */
        t0 = wt_live(area, s, pad, l, r, n, cycles, f);
        hold = s->v.w.dur == WT_DUR_HOLD;
        ended = s->v.w.t >= s->v.w.dur;
    }
    else
    {
        t0 = s->v.w.t;
        hold = s->v.w.dur == WT_DUR_HOLD;
        const struct wt_cache *c = (const struct wt_cache *)(area + WTA_CACHE);
        const int16_t *tab = wt_cache_get(c, s->table);
        const int16_t *msrc = ((const struct wt_heap *)(area + WTA_HEAP))->msrc;
        int got = wt_render_set(&s->v.w, tab == msrc && tab ? D2_BLOCK : tab, l, r, n, cycles, wt_guard(area, s, n, f)); /* writes
                                                                         [0, got); the D2 copy if it is this block's */
        for (int i = tab && got > 0 ? got : 0; i < n; i++)
            l[i] = r[i] = 0.0f; /* the rest silence, as the zeroed buffer it once added into */
        ended = s->v.w.t >= s->v.w.dur;
    }
held:;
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

/* live_scan: a Wavetable pad's five rows beside its Wave mixed into h (see THE LIVE ROWS), each its store's own value:
   from the places chop_defaults' run gives them beside P_WT's kept place (wt_pad_table has just checked it), or, in a
   store laid out otherwise, from one walk (get_note: the same values) */
static uint32_t rows_mix(uint8_t *area, const uint8_t *st, uint32_t h)
{
    const uint8_t *e = *(const uint8_t *const *)(st + 4);
    unsigned n = e ? *(const uint16_t *)(st + 0xa) : 0u, b = (area + WTA_IDX)[(st[8] & 1u) * 2u + 1u];
    const uint8_t *q = e + 8u * b; /* P_WT's entry; Position, Sweep, Decay, Detune after it, Unison 11 on */
    int32_t v[N_ALL];
    if (b + 11u < n && *(const uint16_t *)(q + 8) == P_WT_POS && *(const uint16_t *)(q + 16) == P_WT_SWEEP &&
        *(const uint16_t *)(q + 24) == P_WT_DECAY && *(const uint16_t *)(q + 32) == P_WT_DETUNE &&
        *(const uint16_t *)(q + 88) == P_WT_UNISON)
    {
        v[N_POS] = *(const int32_t *)(q + 12);
        v[N_SWEEP] = *(const int32_t *)(q + 20);
        v[N_DECAY] = *(const int32_t *)(q + 28);
        v[N_DETUNE] = *(const int32_t *)(q + 36);
        v[N_UNISON] = *(const int32_t *)(q + 92);
    }
    else
        get_note(st, v);
    h = (h ^ (uint32_t)v[N_POS]) * 16777619u;
    h = (h ^ (uint32_t)v[N_SWEEP]) * 16777619u;
    h = (h ^ (uint32_t)v[N_DECAY]) * 16777619u;
    h = (h ^ (uint32_t)v[N_DETUNE]) * 16777619u;
    return (h ^ (uint32_t)v[N_UNISON]) * 16777619u;
}

/* live_scan, pad k playing table t: the table its notes play meanwhile (THE TABLE A NOTE NEEDS) - a bit for the GUI's
   `want` while t is not drawn whole (and until two audio blocks after it is), else 0 */
static uint32_t keep(struct wt_live *L, const struct wt_cache *c, unsigned k, int t)
{
    unsigned a = L->lr[k] & 31u;
    if (a == (unsigned)t + 1u)
        return 0; /* steady */
    if (!wt_cache_get(c, t))
        L->lr[k] = (uint8_t)a;
    else if (!(L->lr[k] & 0x80u))
    {
        L->lr[k] = (uint8_t)(a | 0x80u);
        L->lrs[k] = (uint8_t)AUDIO_BLOCKS;
    }
    else if ((uint8_t)(AUDIO_BLOCKS - L->lrs[k]) >= 2u)
    { /* every note of the pad has moved to t (each looks every block) */
        L->lr[k] = (uint8_t)(t + 1);
        return 0;
    }
    return a ? 1u << (a - 1u) : 0u;
}

/* The disk task, each pass (wt_fileop), once an audio block: every Wavetable pad's rows mixed (a row moved: gen + 1,
   and the pad's sounding notes take it) and the tables pads keep for their notes (keep: the mask the GUI ORs into its
   `want`). Here, not in the GUI frame: the disk task polls its queue in a loop of its own between commands, so this
   costs the screens nothing. The stores are read as the audio task's note start reads them (a word is a word). */
static __attribute__((noinline)) void live_scan(uint8_t *area)
{
    struct wt_live *L = LIVE(area);
    const struct wt_cache *c = (const struct wt_cache *)(area + WTA_CACHE);
    uint8_t now = (uint8_t)AUDIO_BLOCKS;
    if (L->scan == now)
        return;
    L->scan = now;
    wt_fr1_step(); /* 2.7: the Wavetable's frame-pair copy the audio task asked for, if any (wt_dsp.c FR1) */
    uint32_t mix = 0x811c9dc5u, kept = 0, waits = 0;
    for (unsigned k = 0; k < 16u; k++)
    {
        const uint8_t *st = (const uint8_t *)(APP_PADS + (k >> 2) * 0xf0u + (k & 3u) * 0x30u);
        int t = pad_table(area + WTA_IDX, st, -1);
        if (t < 0)
            continue;
        uint32_t x = keep(L, c, k, t);
        kept |= x;
        waits |= (uint32_t)((L->lr[k] & 31u) != (unsigned)t + 1u);
        mix = rows_mix(area, st, (mix ^ (k << 8 | (unsigned)t)) * 16777619u);
    }
    if (!waits)
        L->noroom = 0; /* every pad's table whole: room or not, nothing is waiting */
    L->keep = L->noroom ? 0u : kept;
    if (mix != L->hash)
    {
        L->hash = mix;
        L->gen = (uint8_t)((L->gen + 1u) & LV_GEN);
    }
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
        struct wt_live *L = LIVE(area);
        uint32_t want = L->keep; /* the tables pads keep for their notes (live_scan) */
        const uint8_t *st = (const uint8_t *)APP_PADS;
        uint32_t ids = IX_IDS;
        __asm__("" : "+r"(ids)); /* (in a register for the whole loop) */
        do
        { /* the 16 pads' stores, row by row (pad_store's) */
            const uint8_t *end = st + 4u * 0x30u;
            do
            {
                int t = pad_table_ix(area + WTA_IDX, st, ids);
                if (t >= 0)
                    want |= 1u << t;
                st += 0x30u;
            } while (st != end);
            st += 0xf0u - 4u * 0x30u;
        } while (st != (const uint8_t *)(APP_PADS + 4u * 0xf0u));
        h->touch = 1; /* (before the scratch is read: wt_rescue, below) */
        DMB();
        int r = wt_cache_step(c, h->work, want); /* draws a part of a table: ~1 M instructions at most (wt_dsp.c) */
        DMB();
        h->touch = 0;
        if (r == WT_STEP_IDLE)
        { /* nothing drawn, no slot changed (wt_dsp.c) */
            if (h->work)
            { /* nothing left to draw: the scratch goes back */
                fw_crit_in();
                drop_work(h);
                fw_crit_out();
            }
            if (L->mj || (L->drew && !L->mt))
            { /* fast memory: a copy step, a wait or a look for a table to copy is due (d2_step); else nothing of it
                 runs and the frame costs what it did */
                d2_drop(c, h, L); /* (before the copy reads the slot: take_out may have emptied it) */
                d2_step(c, h, L, want);
            }
        }
        else
        {
            d2_drop(c, h, L); /* fast memory: this step may have given the copied slot to another table (wt_cache_step's
                                 victim, its count 0 first and one frame a step at most): msrc cleared here, WT_FRAMES
                                 steps before that table can be whole there */
            if (r >= WT_STEP_BLOCK)
            { /* a slot needs a block: the scratch (the lowest block) goes back
                 first, so the table goes where it was and the scratch below it */
                fw_crit_in();
                drop_work(h);
                c->base[r - WT_STEP_BLOCK] = (int16_t *)take(WT_TABLE_BYTES, WORK_BYTES + 16u); /* only with room for
                                                       the scratch as well: a block without it would sit there silent */
                if (!c->base[r - WT_STEP_BLOCK])
                    L->noroom = 1; /* no room: no older table is kept for a pad (live_scan) */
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
            else
                L->drew = 1;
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
    wt_fr1_touch(); /* the blocks go back to the heap: FR1's copies of them stale first (wt_dsp.c) */
    for (int s = 0; s < WT_SLOTS; s++)
    {
        if (!c->base[s] || (done && c->frames[s] != WT_FRAMES))
            continue;
        if (c->base[s] == h->msrc)
            h->msrc = 0; /* fast memory: its D2 copy is not read from here on (the GUI drops it at its next step) */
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

/* A pass that runs no command although one waits (saveload.h sl_fileop): the last one has returned, the GUI may go on */
void wt_fileop_idle(uint8_t *area)
{
    struct wt_heap *h = (struct wt_heap *)(area + WTA_HEAP);
    h->busy = 0;
    if (!h->giving)
        h->hold = 0;
}

/* The heap for the disk task between two commands (clipgrp.c), as wt_fileop gives it to one: 0 = the GUI is in it, the next
   pass. wt_fileop_idle gives it back */
int wt_heap_in(uint8_t *area)
{
    struct wt_heap *h = (struct wt_heap *)(area + WTA_HEAP);
    h->hold = 1;
    DMB();
    if (h->gui_in)
        return 0; /* (hold goes in this pass's wt_fileop) */
    heap_cmd(h);
    return 1;
}

/* A pass that does not come to wt_fileop because a script is being read (scr_load.c, 2.13): the rows stay live */
void wt_live_pass(uint8_t *area)
{
    live_scan(area);
}

/* Stock's file commands that use the SDRAM heap (research 12-20: only these reach tinyxml): settings load 0x04, project
   load 0x22, Pack 0x23, Clean 0x24, and Save / Save As (0x20 / 0x21) when they also export the Ableton set (flag set;
   Save As always does). The settings save 0x05 (~10 KB) needs the GUI held off but not the tables back. */
int wt_fileop(uint8_t *area, uint8_t *mgr)
{
    struct wt_cache *c = (struct wt_cache *)(area + WTA_CACHE);
    struct wt_heap *h = (struct wt_heap *)(area + WTA_HEAP);
    h->busy = 0; /* the command the last pass let run has returned (one a pass) */
    live_scan(area);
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
    if (!give && cmd != 0x05 && cmd != SL_CMD)   /* a .clip / .seq (saveload.h): as the settings save */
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
