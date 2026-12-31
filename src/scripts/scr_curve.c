/*
 * SCRIPT's engine (2.13): the curves that are made ahead. Inside: scr_eng.h.
 *
 * A script that reads the clock alone, and is too heavy to be called in every block, is called by the disk task
 * instead, once a point, 96 points a beat; the audio task reads between two points. Two sets of them are kept:
 *   the ring   8 beats, from where it plays
 *   the head   the first 4 beats, ready before Play is pressed: Play jumps there, and the ring is behind until the disk
 *              task has come round
 * Where neither has the point, the last value stays.
 *
 * WHEN A POINT IS STILL GOOD. A curve that hangs on the place alone is good for ever. One that reads the tempo, the
 * seconds or Math.random() is good for one Play, one that reads clock.playing until the next Play or Stop: that is its
 * generation. After another tempo the points of the first kind are made again, from where it plays, while the old ones
 * are still read.
 *
 * TWO TASKS. The disk task writes, the audio task reads and may come in between any two instructions of it: a point is
 * written before `end` says that it is there, and `first` has passed a point before its place is used again.
 */
#include <stdint.h>
#include "scripts/scr_eng.h"

/* (nothing that gcc would make a memset or a memcpy of: test_bank2.py) */
#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")

/* no other point is begun past this many steps: 8,000 a pass at the very most, 0.5 ms */
#define PIECE_STEPS 4000u
#define POINT_STEPS 16u                    /* what a point takes besides its call */
#define ALL_MADE 0x7fffffff                /* how_soon: nothing to do */

/* what the points are made for: another number, and they are not good any more */
SCR_INLINE uint32_t curve_generation(const struct script_engine *e, unsigned uses)
{
    if (uses & SC_U_PLAYING)
        return e->turns + 1u;
    return uses & (SC_U_TEMPO | SC_U_RANDOM) ? e->plays + 1u : 0u;
}

/* the head is what plays at its place: always, or only since a Play from beat 0 */
SCR_INLINE int head_is_good(unsigned uses, unsigned playing, unsigned from_start)
{
    return !(uses & (SC_U_PLAYING | SC_U_TEMPO | SC_U_RANDOM)) || (playing && from_start);
}

SCR_INLINE unsigned ring_slot(int32_t point)
{
    const int32_t slot = point % RING_POINTS;
    return (unsigned)(slot < 0 ? slot + RING_POINTS : slot);
}

/* ---- audio task ---- */

/* where the clock is in every curve */
SCR_INLINE void find_point(struct script_engine *e)
{
    const double place = e->now.beats * POINTS_A_BEAT;
    double whole;
    __asm__("vrintm.f64 %P0, %P1" : "=w"(whole) : "w"(place));
    const int32_t point = (int32_t)whole;
    const unsigned slot = ring_slot(point);
    e->point = point;
    e->past_point = (float)(place - whole);
    e->slot = (uint16_t)slot;
    e->next_slot = (uint16_t)(slot + 1u < RING_POINTS ? slot + 1u : 0u);
}

/* curve n's value for all that follow it */
SCR_INLINE void read_curve(struct script_engine *e, unsigned n)
{
    const struct curve *c = &e->curve[n];
    const unsigned uses = c->uses;
    const int32_t point = e->point;
    const float *here, *next;
    if (point >= c->first && point + 1 < c->end && c->generation == curve_generation(e, uses)) {
        here = &c->points[RING_AT + e->slot];
        next = &c->points[RING_AT + e->next_slot];
    } else if (point >= 0 && point + 1 < c->head_end && head_is_good(uses, e->now.playing, e->from_start)) {
        here = &c->points[point];
        next = here + 1;
    } else
        return;
    const float value = *here + (*next - *here) * e->past_point;
    for (uint32_t left = e->followers[n]; left; left &= left - 1u)
        e->value[n][__builtin_ctz(left)] = value;
}

void scr_read_curves(struct script_engine *e, const struct scr_ready *ready)
{
    find_point(e);
    for (uint32_t left = e->curved; left; left &= left - 1u) {
        const unsigned n = (unsigned)__builtin_ctz(left);
        if (ready->prog[n])
            read_curve(e, n);
        else
            e->lists_due = 1;              /* it has gone, its points with it */
    }
}

/* ---- disk task ---- */

void scr_new_curve(struct curve *c, const struct sc_prog *p, float *points)
{
    c->points = points;
    c->uses = p->uses;
    c->first = c->end = 0;
    c->from = c->next = 0;
    c->generation = 0;
    c->ring_tempo = 0;
    c->head_bpm = 0.0f;
    c->head_play = 0;
    c->head_end = c->head_next = 0;
    c->last_good = 0.0f;
    c->bad_points = 0;
}

struct clock_view {                        /* the clock, as one block left it */
    struct moment now;
    int32_t point;
    unsigned from_start;
    uint32_t plays, tempos;
};

static void look_at_clock(const struct script_engine *e, struct clock_view *view)
{
    uint32_t moves;
    do {                                   /* (again, if a block came in between) */
        moves = e->clock_moves;
        view->now.beats = *(const volatile double *)&e->now.beats;
        view->now.seconds = *(const volatile double *)&e->now.seconds;
        view->now.tempo = *(const volatile double *)&e->now.tempo;
        view->now.block_beats = *(const volatile double *)&e->now.block_beats;
        view->now.playing = *(const volatile uint32_t *)&e->now.playing;
        view->from_start = *(const volatile uint8_t *)&e->from_start;
        view->point = e->point;
        view->plays = e->plays;
        view->tempos = e->tempos;
    } while (moves != e->clock_moves);
}

/* the head is made again for another tempo, and, with Math.random(), once a Play has heard it */
static void refresh_head(struct curve *c, unsigned uses, const struct clock_view *clock)
{
    if (uses & SC_U_TEMPO && c->head_bpm != (float)clock->now.tempo) {
        c->head_bpm = (float)clock->now.tempo;
        c->head_next = 0;
    }
    const int heard = !clock->now.playing || clock->point >= HEAD_POINTS;
    if (uses & SC_U_RANDOM && c->head_play != clock->plays && heard) {
        c->head_play = clock->plays;
        c->head_next = 0;
    }
}

/* the first point that the ring needs: where it plays, or the head's end while the head plays */
static int32_t ring_start(const struct curve *c, unsigned uses, const struct clock_view *clock, uint32_t generation)
{
    const int in_head = clock->point >= 0 && clock->point < HEAD_POINTS;
    const int head_made = c->head_end > HEAD_POINTS && c->head_next > HEAD_POINTS;
    const int other_tempo = uses & SC_U_TEMPO && c->ring_tempo != clock->tempos && c->generation == generation;
    if (in_head && head_made && !other_tempo && head_is_good(uses, clock->now.playing, clock->from_start))
        return HEAD_POINTS;
    return clock->point;
}

/* the ring begins again where it plays, if it has nothing there or what it has is not good any more */
static void refresh_ring(struct curve *c, unsigned uses, const struct clock_view *clock, uint32_t generation)
{
    const int32_t from = ring_start(c, uses, clock, generation);
    c->from = from;
    if (c->generation != generation || from < c->first || from > c->end) {
        c->end = c->first;                 /* (empty, for a block that comes in between) */
        c->first = from;
        c->end = from;
        c->next = from;
        c->generation = generation;
        c->ring_tempo = clock->tempos;
    } else if (uses & SC_U_TEMPO && c->ring_tempo != clock->tempos) {
        c->ring_tempo = clock->tempos;
        c->next = from;
    } else if (c->next < from)
        c->next = from;
}

/* How soon a curve needs its next point, a smaller number first: a ring less than a beat ahead, then the heads, then
   the rest of the rings. *in_head: that point is the head's */
static int32_t how_soon(const struct curve *c, int *in_head)
{
    const int32_t ahead = c->next - c->from;
    *in_head = 0;
    if (ahead < POINTS_A_BEAT)
        return ahead;
    if (c->head_next <= HEAD_POINTS) {
        *in_head = 1;
        return POINTS_A_BEAT + c->head_next;
    }
    return ahead < RING_POINTS - 1 ? 2 * RING_POINTS + ahead : ALL_MADE;
}

/* the curve that needs a point the soonest -> its script, or SCR_MAX: they are all made */
static unsigned pick_curve(struct script_engine *e, const struct scr_ready *ready, const struct clock_view *clock,
                           int *in_head)
{
    int32_t soonest = ALL_MADE;
    unsigned picked = SCR_MAX;
    for (uint32_t left = e->curved & ~e->stopped; left; left &= left - 1u) {
        const unsigned n = (unsigned)__builtin_ctz(left);
        const struct sc_prog *p = ready->prog[n];
        struct curve *c = &e->curve[n];
        if (!p || !c->points || !ready->inst[n][SCR_ALL])
            continue;
        int head;
        refresh_head(c, p->uses, clock);
        refresh_ring(c, p->uses, clock, curve_generation(e, p->uses));
        const int32_t soon = how_soon(c, &head);
        if (soon < soonest) {
            soonest = soon;
            picked = n;
            *in_head = head;
        }
    }
    return picked;
}

static void keep_in_head(struct curve *c, float value)
{
    const int32_t point = c->head_next;
    *(volatile float *)&c->points[point] = value;
    c->head_next = (uint16_t)(point + 1);
    if (c->head_end <= point)
        c->head_end = (uint16_t)(point + 1);
}

static void keep_in_ring(struct curve *c, float value)
{
    const int32_t point = c->next;
    if (point - c->first >= RING_POINTS)   /* (its place is the oldest one's) */
        c->first = point - RING_POINTS + 1;
    *(volatile float *)&c->points[RING_AT + ring_slot(point)] = value;
    c->next = point + 1;
    if (c->end <= point)
        c->end = point + 1;
}

/* what a call gave, or the last good value: -> 0 once a second's worth of points had none */
static int good_value(struct curve *c, float *value, double beat_seconds)
{
    if (scr_is_number(*value)) {
        *value = scr_within(*value);
        c->last_good = *value;
        c->bad_points = 0;
        return 1;
    }
    *value = c->last_good;
    c->bad_points++;
    return (double)c->bad_points * beat_seconds < POINTS_A_BEAT;
}

/* the points that follow, for as many steps as a piece has */
static void make_points(struct script_engine *e, unsigned n, const struct clock_view *clock, int in_head)
{
    struct curve *c = &e->curve[n];
    const struct sc_prog *p = scr_ready_of(e)->prog[n];
    struct sc_inst *in = scr_ready_of(e)->inst[n][SCR_ALL];
    const double beat_seconds = 60.0 / clock->now.tempo;
    struct moment at = clock->now;
    at.playing |= (unsigned)in_head;
    for (unsigned steps = 0; steps <= PIECE_STEPS; steps += in->used + POINT_STEPS) {
        const int32_t point = in_head ? c->head_next : c->next;
        if (in_head ? point > HEAD_POINTS : point - c->from >= RING_POINTS - 1)
            return;
        float value;
        at.beats = (double)point / POINTS_A_BEAT;
        at.seconds = at.beats * beat_seconds;
        if (!in_head)
            at.seconds += clock->now.seconds - clock->now.beats * beat_seconds;
        scr_tell_clock(in, p->uses, &at);
        const int result = sc_call(p, in, SC_CALL_STEPS, &value);
        if (result != SC_OK || !good_value(c, &value, beat_seconds)) {
            scr_stop(e, n, in, result != SC_OK ? result : SC_E_RESULT);
            return;
        }
        if (in_head)
            keep_in_head(c, value);
        else
            keep_in_ring(c, value);
    }
}

/* On each pass of the disk task: a piece of the curve that needs it most */
void scr_ahead(void)
{
    struct script_engine *e = scr_engine(j3_block_b2());
    if (!e || !e->curved || !e->clock_moves)
        return;
    struct clock_view clock;
    int in_head = 0;
    look_at_clock(e, &clock);
    const unsigned n = pick_curve(e, scr_ready_of(e), &clock, &in_head);
    if (n < SCR_MAX)
        make_points(e, n, &clock, in_head);
}
