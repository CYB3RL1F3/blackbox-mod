/*
 * SCRIPT's engine (2.13): who follows which script, the clock, the calls of each block. Inside: scr_eng.h.
 *
 * THE CLOCK is the coming block's: seqsrc_tick runs before the engine adds the block to its sample count (repeat.c).
 * Playing, the place comes from the three words that a tempo change, a MIDI clock and Play write (a tick, the sample it
 * was at, the BPM), without the rounding to a tick: it moves by the same step in every block. Stopped, it goes on from
 * there at the tempo.
 *
 * THE CEILING. A call stops at SC_CALL_STEPS (4,000); all together take BLOCK_STEPS (8,000) in a block. What a call
 * will take is not known before it is made: what the last ones took is counted on, so a script that suddenly takes more
 * can go over that, once and by less than one call. Those that do not fit wait with their last value, and the first
 * that waited is the first of the next block: each has its turn. The light ones always run, before the others (640
 * steps at most, all 16).
 *
 * A PROGRAM OR AN INSTANCE THAT GOES. scr_ready.prog is asked anew in every block. An instance goes alone only once
 * scr_insts has answered without it, and then the calls are listed again before the next one is made.
 */
#include <stdint.h>
#include "scripts/scr_eng.h"
#include "padfx/padfx.h"
#include "midi/pgm.h"

/* (nothing that gcc would make a memset or a memcpy of: test_bank2.py) */
#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")

#define BLOCK_STEPS 8000
#define STEPS_UNKNOWN SC_CALL_STEPS        /* script_call.steps: not called yet */
#define SECOND_BLOCKS 375u
#define CLOCK_USES (SC_U_BEATS | SC_U_TEMPO | SC_U_PLAYING)
#define NOW_USED 0x8000u                   /* script_call.uses, besides SC_U_*: level 2, whose timers read v[SC_NOW] */
_Static_assert(!(NOW_USED & (CLOCK_USES | SC_U_AUDIO | SC_U_NOTE | SC_U_LIVE | SC_U_RANDOM)), "NOW_USED");

/* the engine's clock, in its object (seqsrc_tick's argument) */
#define ENGINE_SAMPLE       0x00u          /* 64 bits: samples since power-on */
#define ENGINE_BASE_TICK    0x08u          /* 64 bits: a tick, .. */
#define ENGINE_BASE_SAMPLE  0x10u          /* 64 bits: .. and the sample it was at */
#define ENGINE_BPM          0x18u
#define ENGINE_PLAYING      0x38u
#define TICKS_A_BEAT        960.0
#define FRAMES_A_MINUTE     2880000.0
#define FRAMES_A_TICK_BPM   3000.0         /* a tick lasts this / BPM */
/* playing, the clock goes back by more than a MIDI clock's corrections: a new Play (a MIDI Start), no Stop seen */
#define PLAYED_AGAIN_BEATS  0.5

/* the app's cells: the pads', the sequences' (4 patterns each: Step Len, Transpose ..), and its FX's (the Delay, the
   Reverb, the EQ with the macros' own slots, FX 3, FX 4) */
#define APP_PAD_CELLS       (0x24020088u + 0x1840u)
#define PAD_ROW_BYTES       0xf0u
#define PAD_CELL_BYTES      0x30u
#define APP_PATTERN_CELLS   (0x24020088u + 0x1c00u)
#define PATTERN_ROW_BYTES   0x370u
#define PATTERN_CELL_BYTES  0x2cu
#define PATTERNS_A_ROW      16u
#define ROWS                4u
#define COLUMNS             4u
#define APP_FX_CELLS        (0x24020088u + 0x2fc0u)
#define FX_CELL_BYTES       0x18u
#define FX_CELLS            5u
#define CELL_SLOTS          0x10u
#define CELL_SLOT_COUNT     0x14u
#define MOST_SLOTS          64u
struct mod_slot {
    int32_t amount;
    uint16_t source, setting;
    int16_t number;
    uint16_t unused;
};

/* a slot of a script that there is no room for */
static const float no_value;

/* it hears its pad: a call a pad, each with an instance of its own */
SCR_INLINE int is_by_pad(const struct sc_prog *p)
{
    return p->uses & (SC_U_AUDIO | SC_U_NOTE);
}

/* ---- who follows whom ---- */

/* Any task: a slot on script `code` is there. The address of its value for this pad; it is worked out from now on */
const float *scr_value(unsigned code, unsigned pad)
{
    uint8_t *j = j3_block_b2();
    struct script_engine *e = scr_engine(j);
    const unsigned n = SCR_NUM(code);
    if (!e || n >= SCR_MAX || pad > SCR_ALL)
        return &no_value;
    const uint32_t bit = 1u << pad;
    if (!(e->followers[n] & bit) || !(e->in_use >> n & 1u)) {
        __atomic_fetch_or(&e->followers[n], bit, __ATOMIC_SEQ_CST);
        __atomic_fetch_or(&e->in_use, 1u << n, __ATOMIC_SEQ_CST);
        e->lists_due = 1;
        EQ_LOOK(j) = 1;                    /* the GUI's frames look at the slots from now on */
    }
    if (!(PF_GATE(j) & PF_SCR))
        pf_open(j, PF_SCR);
    return &e->value[n][pad];
}

/* adds the scripts that this cell's slots follow, for `place` */
SCR_INLINE void look_at_cell(uint32_t cell, unsigned place, uint32_t *followers)
{
    unsigned count = *(const uint16_t *)(cell + CELL_SLOT_COUNT);
    if (!count)
        return;
    const struct mod_slot *slot = *(const struct mod_slot *const *)(cell + CELL_SLOTS);
    if (!slot || count > MOST_SLOTS)
        return;
    for (; count; count--, slot++)
        if (SCR_IS_SRC(slot->source))
            followers[SCR_NUM(slot->source)] |= 1u << place;
}

/* who follows which script, by all the slots of the project */
static void look_at_cells(uint32_t *followers)
{
    for (unsigned n = 0; n < SCR_MAX; n++)
        *(volatile uint32_t *)&followers[n] = 0;
    for (unsigned row = 0; row < ROWS; row++) {
        const uint32_t pads = APP_PAD_CELLS + row * PAD_ROW_BYTES;
        const uint32_t patterns = APP_PATTERN_CELLS + row * PATTERN_ROW_BYTES;
        for (unsigned column = 0; column < COLUMNS; column++)
            look_at_cell(pads + column * PAD_CELL_BYTES, row * COLUMNS + column, followers);
        for (unsigned i = 0; i < PATTERNS_A_ROW; i++)
            look_at_cell(patterns + i * PATTERN_CELL_BYTES, SCR_ALL, followers);
    }
    for (unsigned i = 0; i < FX_CELLS; i++)
        look_at_cell(APP_FX_CELLS + i * FX_CELL_BYTES, SCR_ALL, followers);
}

/* GUI task, once a frame from the first slot on: every slot of the project is looked at, so no way to change them (a
   load, UNDO, a paste, Clear ..) has to be told. Scripts that nobody follows any more are let go. scr_keep each time:
   it may have had to wait for a load */
void scr_slots(void)
{
    uint8_t *j = j3_block_b2();
    struct script_engine *e = scr_engine(j);
    if (!e)
        return;
    uint32_t followers[SCR_MAX], in_use = 0, moved = 0;
    look_at_cells(followers);
    for (unsigned n = 0; n < SCR_MAX; n++) {
        moved |= followers[n] ^ e->followers[n];
        e->followers[n] = followers[n];
        if (followers[n])
            in_use |= 1u << n;
    }
    moved |= in_use ^ e->in_use;
    e->in_use = in_use;
    if (moved)
        e->lists_due = 1;
    if (in_use && !(PF_GATE(j) & PF_SCR))
        pf_open(j, PF_SCR);
    scr_keep(in_use);
    EQ_LOOK(j) = 1;                        /* the next frame too (wavetable_b2.c) */
}

/* Disk task: the instances that script n takes now, a bit a place. Those left out go after this */
uint32_t scr_insts(unsigned n, const struct sc_prog *p)
{
    struct script_engine *e = scr_engine(j3_block_b2());
    const uint32_t followers = e ? e->followers[n] : 0u;
    if (e && followers != e->listed[n])
        e->lists_due = 1;
    if (!followers || is_by_pad(p))
        return followers;
    return 1u << SCR_ALL;
}

/* Disk task: script n is about to be p. Nothing of an earlier script n is left, nor of a call that went wrong */
void scr_begins(unsigned n, const struct sc_prog *p, void *room)
{
    struct script_engine *e = scr_engine(j3_block_b2());
    if (!e || n >= SCR_MAX)
        return;
    scr_new_curve(&e->curve[n], p, scr_curved(p) ? room : 0);
    __atomic_fetch_and(&e->stopped, ~(1u << n), __ATOMIC_SEQ_CST);
    e->lists_due = 1;                      /* (it may have the address of the program before) */
}

__attribute__((noinline)) void scr_stop(struct script_engine *e, unsigned n, const struct sc_inst *in, int result)
{
    __atomic_fetch_or(&e->stopped, 1u << n, __ATOMIC_SEQ_CST);
    e->lists_due = 1;
    scr_stopped(n, in, result);
}

/* ---- the lists ---- */

/* the pad gives what script p reads of its sound */
static void hear_pad(struct script_engine *e, unsigned q, const struct sc_prog *p)
{
    unsigned want = p->uses & SC_U_AUDIO;
    if (!want)
        return;
    if (want & SC_U_POINTS && p->points == 32u)
        want |= WANT_32;
    else if (want & SC_U_POINTS)
        want |= p->points == 16u ? WANT_16 : WANT_8;
    e->want[q] |= (uint8_t)want;
    e->heard_pads |= (uint16_t)(1u << q);
}

/* the values that no slot reads any more are 0: so they are when one comes back */
static void clear_values(struct script_engine *e, unsigned n, uint32_t followers)
{
    for (unsigned q = 0; q < PLACES; q++)
        if (!(followers >> q & 1u))
            *(volatile float *)&e->value[n][q] = 0.0f;
}

/* script n is called in every block, with the instance of `place` for all `readers` */
static void list_call(struct script_engine *e, unsigned n, const struct sc_prog *p, unsigned place, uint32_t readers)
{
    struct script_call *call = &e->call[e->calls++];
    call->program = p;
    call->instance = scr_ready_of(e)->inst[n][place];
    call->value = e->value[n];
    call->readers = readers;
    call->uses = (uint16_t)(p->uses | (p->level != 1u ? NOW_USED : 0u));
    call->steps = p->most && p->most < STEPS_UNKNOWN ? p->most : STEPS_UNKNOWN;
    call->bad_blocks = 0;
    call->waited = 0;
    call->script = (uint8_t)n;
    call->place = (uint8_t)place;
}

/* the calls of script n: one, or one a pad that follows it */
static void list_calls(struct script_engine *e, unsigned n, const struct sc_prog *p, uint32_t followers)
{
    if (!is_by_pad(p)) {
        list_call(e, n, p, SCR_ALL, followers);
        return;
    }
    for (uint32_t left = followers; left; left &= left - 1u) {
        const unsigned place = (unsigned)__builtin_ctz(left);
        list_call(e, n, p, place, 1u << place);
        if (place < PADS)
            hear_pad(e, place, p);
    }
}

/* which way each script runs -> `light`, the others are live or curved */
static uint32_t sort_scripts(struct script_engine *e, const struct scr_ready *ready, uint32_t *live)
{
    uint32_t light = 0, curved = 0, awaited = 0;
    unsigned uses = 0;
    *live = 0;
    for (unsigned n = 0; n < SCR_MAX; n++) {
        const uint32_t bit = 1u << n;
        const struct sc_prog *p = e->in_use & ~e->stopped & bit ? ready->prog[n] : 0;
        e->listed[n] = e->followers[n];
        clear_values(e, n, p ? e->listed[n] : 0u);
        if (!p) {
            awaited |= e->in_use & ~e->stopped & bit;
            continue;
        }
        if (!e->listed[n])
            continue;
        uses |= p->uses;
        if (scr_curved(p))
            curved |= bit;
        else if (sc_ahead(p))
            light |= bit;
        else
            *live |= bit;
    }
    e->awaited = awaited;
    e->curved = curved;
    const unsigned read = curved || uses & CLOCK_USES;
    if (read && !e->clock_read)
        e->now.playing = 0;        /* the clock has stood still: move_clock takes the seconds from the place again */
    e->clock_read = (uint8_t)read;
    return light;
}

/* A script or a slot more or less: which way each script runs, what each pad gives */
static void list_scripts(struct script_engine *e, const struct scr_ready *ready)
{
    uint32_t live;
    e->lists_due = 0;
    e->heard_pads = 0;
    e->calls = 0;
    for (unsigned q = 0; q < PADS; q++)
        *(volatile uint8_t *)&e->want[q] = 0;
    for (uint32_t left = sort_scripts(e, ready, &live); left; left &= left - 1u) {
        const unsigned n = (unsigned)__builtin_ctz(left);
        list_calls(e, n, ready->prog[n], e->listed[n]);
    }
    e->light_calls = e->first_call = e->calls;
    for (uint32_t left = live; left; left &= left - 1u) {
        const unsigned n = (unsigned)__builtin_ctz(left);
        list_calls(e, n, ready->prog[n], e->listed[n]);
    }
    scr_forget_pads(e);
}

/* The lists are looked at again when something has changed, or a program that was not there has come */
static __attribute__((noinline)) void look_at_lists(struct script_engine *e, const struct scr_ready *ready)
{
    uint32_t changed = e->lists_due;
    for (uint32_t left = e->awaited; left; left &= left - 1u)
        changed |= ready->prog[__builtin_ctz(left)] != 0;
    if (changed)
        list_scripts(e, ready);
}

/* ---- the clock ---- */

/* one of the engine's 64-bit counts (no call: the compiler's own conversion is one) */
SCR_INLINE double engine_count(const uint8_t *at)
{
    return (double)*(const int32_t *)(at + 4) * 4294967296.0 + (double)*(const uint32_t *)at;
}

/* Play, or the first block here while it plays: the seconds since Play, or since beat 0 after a lead-in. `frames` is
   since the engine's base sample: a Play that began in the middle of a song has its base there */
static double seconds_since_play(double tempo, double beats, double base_tick, double frames)
{
    if (base_tick > 0.0 && frames < 2.0 * BLOCK_FRAMES)
        return frames / FRAMES_A_SECOND;
    return beats * 60.0 / tempo;
}

static __attribute__((noinline)) void move_clock(struct script_engine *e, const uint8_t *engine)
{
    struct moment *now = &e->now;
    const unsigned playing = engine[ENGINE_PLAYING] != 0;
    const float bpm = *(const float *)(engine + ENGINE_BPM);
    if (bpm != e->bpm) {
        e->bpm = bpm;
        now->tempo = (double)bpm;
        now->block_beats = now->tempo * BLOCK_FRAMES / FRAMES_A_MINUTE;
        e->tempos++;
    }
    double beats = now->beats + now->block_beats;
    double seconds = now->seconds + BLOCK_FRAMES / FRAMES_A_SECOND;
    if (playing) {
        const double base_tick = engine_count(engine + ENGINE_BASE_TICK);
        const double frames = engine_count(engine + ENGINE_SAMPLE) + (double)BLOCK_FRAMES -
                              engine_count(engine + ENGINE_BASE_SAMPLE);
        /* (one division, the last: a whole beat comes out whole) */
        beats = (base_tick * FRAMES_A_TICK_BPM + frames * now->tempo) / (TICKS_A_BEAT * FRAMES_A_TICK_BPM);
        if (!now->playing || beats < now->beats - PLAYED_AGAIN_BEATS) {
            seconds = seconds_since_play(now->tempo, beats, base_tick, frames);
            e->from_start = beats >= 0.0 && beats < 0.25;
            e->plays++;
        }
    }
    if (playing != now->playing) {
        now->playing = playing;
        e->turns++;
    }
    now->beats = beats;
    now->seconds = seconds;
    e->clock_moves++;
}

/* ---- the calls ---- */

/* the arrays that it reads: points of a block, its samples */
static __attribute__((noinline)) void feed_arrays(const struct script_call *call, const struct pad_sound *sound)
{
    const unsigned size = call->program->points;
    if (call->uses & SC_U_POINTS)          /* (the sets of 8, 16, 32 are at 0, 8, 24) */
        sc_feed(call->instance, SC_POINTS, sound->points_8 + (size - 8u), size);
    if (call->uses & SC_U_SAMPLES)
        sc_feed(call->instance, SC_SAMPLES, sound->samples, BLOCK_FRAMES);
}

/* what this script reads of its pad's block before: all 0 if the pad was quiet, or if it is no pad */
SCR_INLINE void tell_sound(const struct script_engine *e, const struct script_call *call)
{
    const unsigned sounded = e->sounded_pads >> call->place & 1u;
    const struct pad_sound *sound = sounded ? &e->sound[call->place] : &e->no_sound;
    if (call->uses & SC_U_LEVEL)
        call->instance->v[SC_LEVEL] = sound->level;
    if (call->uses & SC_U_PEAK)
        call->instance->v[SC_PEAK] = sound->peak;
    if (call->uses & (SC_U_POINTS | SC_U_SAMPLES))
        feed_arrays(call, sound);
}

/* 0: the program has gone, or the instance is not there yet */
SCR_INLINE int can_be_called(struct script_engine *e, const struct scr_ready *ready, struct script_call *call)
{
    if (__builtin_expect(ready->prog[call->script] != call->program, 0)) {
        e->lists_due = 1;
        return 0;
    }
    if (__builtin_expect(!call->instance, 0))
        call->instance = ready->inst[call->script][call->place];
    return call->instance != 0;
}

/* an error, or a value that is no number: the last good one stays there, for a second at most */
static __attribute__((noinline)) void went_wrong(struct script_engine *e, struct script_call *call, int result)
{
    if (result != SC_OK)
        scr_stop(e, call->script, call->instance, result);
    else if (++call->bad_blocks >= SECOND_BLOCKS)
        scr_stop(e, call->script, call->instance, SC_E_RESULT);
}

/* what the next call will take: the dearest of the last ones, let down slowly */
SCR_INLINE unsigned expect_steps(unsigned expected, unsigned taken)
{
    if (expected == STEPS_UNKNOWN || taken >= expected)
        return taken;
    return expected - ((expected - taken + 63u) >> 6);
}

#define MOST_WAITED 127u                   /* what script_call.waited holds */

/* Its turn has not come for some blocks: clock.block is the time since its last call, so what adds it up keeps time */
static __attribute__((noinline)) void after_waiting(struct script_call *call)
{
    if (call->uses & SC_U_TEMPO)
        call->instance->v[SC_BLOCK] *= call->waited + 1u;
    call->waited = 0;
}

/* Calls a script, its value goes to all that read it -> the steps it took */
SCR_INLINE int call_script(struct script_engine *e, struct script_call *call)
{
    struct sc_inst *in = call->instance;
    float value;
    if (call->uses & CLOCK_USES)
        scr_tell_clock(in, call->uses, &e->now);
    if (__builtin_expect(call->waited, 0))
        after_waiting(call);
    if (call->uses & SC_U_AUDIO)
        tell_sound(e, call);
    if (call->uses & NOW_USED)
        in->v[SC_NOW] = (double)INS_AUDIO_BLOCKS * (BLOCK_FRAMES / FRAMES_A_SECOND);
    const int result = sc_call(call->program, in, SC_CALL_STEPS, &value);
    if (__builtin_expect(result == SC_OK && scr_is_number(value), 1)) {
        value = scr_within(value);
        call->bad_blocks = 0;
        for (uint32_t left = call->readers; left; left &= left - 1u)
            call->value[__builtin_ctz(left)] = value;
    } else
        went_wrong(e, call, result);
    call->steps = (uint16_t)expect_steps(call->steps, in->used);
    return (int)in->used;
}

/* The light scripts, then the others in their turns, within BLOCK_STEPS. One that has gone in this block (lists_due):
   the rest wait for the next, the lists are not good any more */
SCR_INLINE void call_scripts(struct script_engine *e, const struct scr_ready *ready)
{
    struct script_call *const others = e->call + e->light_calls, *const end = e->call + e->calls;
    struct script_call *const turn = e->call + e->first_call;
    struct script_call *call = others == e->call ? turn : e->call, *waiting = 0;
    int left = BLOCK_STEPS;
    for (unsigned count = e->calls; count && !e->lists_due; count--) {
        if (call->steps > left) {
            waiting = waiting ? waiting : call;
            call->waited += call->waited < MOST_WAITED;
        } else if (can_be_called(e, ready, call))
            left -= call_script(e, call);
        call++;
        if (call == others)
            call = turn;
        else if (call == end)
            call = others;
    }
    if (waiting)
        e->first_call = (uint16_t)(waiting - e->call);
}

/* Audio task, once a block. 1: the next one too */
int scr_tick(const uint8_t *engine, uint8_t *j)
{
    struct script_engine *e = scr_engine(j);
    if (!e)
        return 0;
    const struct scr_ready *ready = scr_ready_of(e);
    if (__builtin_expect(e->lists_due | e->awaited, 0))
        look_at_lists(e, ready);
    if (e->clock_read)
        move_clock(e, engine);
    if (e->curved)
        scr_read_curves(e, ready);
    if (e->calls)
        call_scripts(e, ready);
    e->sounded_pads = 0;
    if (e->heard_pads)
        scr_mark_pads(e);
    return e->in_use != 0u;
}
