/*
 * MOD sequences (step modulation), bank 2 (CYBERBOX). The sequencer side; stepmod.h has the storage and the codes.
 *
 * Mode list: "DispMode:" (0xb7) gets a 4th entry, MOD. Its registry entry (stock's names 0x080ec634, 3 entries) is
 * pointed at mode_names here and its count set to 4, once, from the frame hook (stepmod_frame): without bank 2 the list
 * stays stock's 3 (and a MOD sequence a loaded project holds still never sounds: bank 1 seqfix.c).
 *
 * The editor: a MOD sequence's Piano Roll screen (screen 0x12, the piano view GUI + 0x45e40, its roll widget at
 * + 0x38) shows one bar per step of the shown pattern (cell param 0xc0, its Step Count 0x86 and Step Len 0x85 / 0x88
 * as the roll's grid), bottom = 0, top = 127, every bar in a 1 px grey frame, the selected step's frame white (the
 * same 1 px), the value of the selected step above the lane, and the playhead step marked. Touch: down on a bar
 * selects it and sets its value from the height; moving up / down sets it, moving sideways sets every step crossed to
 * the finger's height (draw). The bottom-right knob changes the selected step by 1 per detent, the top-left knob
 * selects the step. Nothing here plays: a value is written into the app's pattern as a note event with the value as
 * its pitch (stepmod.h). The engine gets the changes once a frame (stepmod_frame, flush): a sequence that is not
 * playing gets the pattern again (FUN_080985a0, as every stock edit path); a playing one gets each changed step's
 * event and each removed event's delete, one post each as stock's roll edits send them (2.6: the whole-layer send
 * posts every layer-0 setting, and the engine relaunches a playing sequence on 0xb7 / 0xbe / 0xc0), at most 32 a frame
 * (the GUI waits while more than 32 posts are pending: FUN_08051788), the rest on the next frames. A change shows on
 * both LTDC layers on the next frame (the partial pass draws the top one: with the transport stopped stock asks for
 * none, and the lane is opaque there).
 * Hidden in MOD: the key strip, the notes and their pitch / velocity / length / PLAY knobs (the roll is ours), the
 * Play Pad picker (stock shows it for every non-PADS mode) and its header button, the header's Event button (the Event
 * page edits a note's pitch / velocity / length / PLAY: it is turned off if it was on). Every sequence option stays
 * (Step Count, Step Len, patterns, loop, swing, scenes, song mode, copy, clear, UNDO, the clipboard, colours, names):
 * they are the cell's.
 * How: the frame hook gives the roll widget and the piano view a vtable copy in the J3 block (as touchload.c does
 * for the browser); the copies' own slots hand everything that is not a MOD sequence to the flash vtables' entries.
 *
 * Source: stepmod_value() for the SEQ modulation source (stepmod.h).
 *
 * Ratchets (ratchet.h) on the PADS / KEYS / MIDI rolls, through the same two vtable copies: in Step Mode with the
 * Event page off, the top-right knob turned down past a note's one-step minimum (where stock's length does nothing)
 * gives the selected note 2, 4, then 8 hits (4 at most at Step Len 1/64); turned up it goes back 8, 4, 2, 1, then
 * stock's length again. The block of a ratcheted note is drawn split: r - 1 one-pixel columns in the roll's background
 * inside the box stock has just filled ([=|=]). Without bank 2 neither copy is installed: stock's knob and blocks.
 */
#include <stdint.h>
#include "stepmod/stepmod.h"
#include "files/saveload.h"
#include "seqs/ratchet.h"
#include "midi/ccabs.h"

#define FN(addr) ((addr) | 1u)
typedef void (*vfn)(void);
typedef uint8_t *(*cell_fn)(uint8_t *app, const void *ref, unsigned layer);
typedef uint32_t (*get_fn)(const void *store, unsigned id);
typedef void (*list_set_fn)(void *list, void *event);
typedef void (*list_del_fn)(void *list, uint32_t id);
typedef void (*renum_fn)(void *list, void *counter, int all);
typedef void (*sync_fn)(uint8_t *app, const void *ref, unsigned layer);
typedef void (*fill_fn)(const int32_t *rect, int colour, uint32_t ctx);
typedef void (*text_fn)(const char *text, const int32_t *rect, int colour, uint32_t ctx);
typedef int (*fmt_fn)(char *buf, unsigned size, const char *fmt, ...);
typedef void (*steplen_fn)(int64_t *out, uint8_t *seq);
typedef void (*draw_fn)(uint8_t *w, const uint8_t *dc);
typedef void (*tick_fn)(uint8_t *w, uint8_t *dirty);
typedef void (*touch_fn)(uint8_t *w, const int32_t *pt, int fid);
typedef int (*msg_fn)(uint8_t *view, const uint16_t *msg);

#define fw_cell      ((cell_fn)FN(0x08097ce8))
#define fw_get       ((get_fn)FN(0x08093e9c))
#define fw_list_set  ((list_set_fn)FN(0x08063b38))
#define fw_list_del  ((list_del_fn)FN(0x08063c08))
#define fw_renum     ((renum_fn)FN(0x08063c58))
#define fw_sync      ((sync_fn)FN(0x080985a0))
#define fw_fill      ((fill_fn)FN(0x0808ea22))
#define fw_text      ((text_fn)FN(0x0808f23c))
#define fw_fmt       ((fmt_fn)FN(0x080c89f4))
#define fw_step_ticks ((steplen_fn)FN(0x0805cac0))
typedef void (*wset_fn)(uint8_t *w, unsigned v);
typedef void (*page_fn)(uint8_t *view, unsigned on);
#define fw_btn_on    ((wset_fn)FN(0x080a3e00))   /* a button's on state (+ 0x96), redrawn */
#define fw_hide      ((wset_fn)FN(0x080bd24c))   /* a widget's hidden byte (+ 0x30), redrawn */
#define fw_event_page ((page_fn)FN(0x080c0480))  /* the Event page on / off: the roll's height, the Event panel */

uint8_t *j3_block_b2(void); /* padshape.c */

/* euclid.c: a EUCLID sequence (PADS + its flag) shown on this screen takes the roll's and the view's slots there */
int eu_on(const uint8_t *view);
void eu_roll_draw(uint8_t *view);
void eu_roll_tick(uint8_t *view, uint8_t *dirty);
void eu_roll_down(uint8_t *view, const int32_t *pt);
int eu_view_msg(uint8_t *view, const uint16_t *msg, msg_fn stock);
void eu_plain(uint8_t *view);
int eu_notify(uint8_t *view, const uint16_t *msg);
int eu_tab_notify(uint8_t *view, const uint16_t *msg);
void eu_frame(void);
void eu_knobs(uint8_t *gui, uint32_t mask);                    /* euclid.c: Step Count's knob stops at 64 on a EUCLID sequence */
void eu_mode_sent(unsigned row, unsigned col, uint32_t mode);
/* euclid.c's struct euclid starts with the EUCLID sequences' bits (bit row x 4 + col): a sequence whose bit is clear is
   not EUCLID, and costs every slot below this one test; a set bit is confirmed from its store (eu_on) */
#define EU_MASK(m) (*(const uint32_t *)((const uint8_t *)(m) - J3_STEPMOD + J3_EUCLID))
#define EU_PEND(m) (((const uint32_t *)((const uint8_t *)(m) - J3_STEPMOD + J3_EUCLID))[1])   /* its second: a flag to write */

#define APP          ((uint8_t *)0x24020088u)
#define APP_IDS      0xe808       /* the app's event id counter */
#define APP_DIRTY    0x8cc4
#define REGISTRY     (*(uint8_t *const volatile *)0x2401f4fcu)   /* stock's parameter registry: id x 0x1c */
#define REG_NAMES    8
#define REG_COUNT    0xc
#define STOCK_NAMES  0x080ec634u  /* PADS, KEYS, MIDI */
#define REF_TAG      0x080eaf38u
#define STEP_TICKS   ((const float *)0x080eca6cu)                 /* Step Len -> quarter notes (960 ticks each) */
#define STEP_LENS    15
#define FMT_D        ((const char *)0x080cf828u)                  /* "%d" */

#define PIANO        0x45e40u     /* GUI + this: the piano view */
#define VIEW_VT      0x080f1658u
#define ROLL_VT      0x080f13dcu
#define TAB_VIEW     0x164a0u     /* GUI + this: the parameter view (a pad's tabs; a sequence's Seq tab: GUI message 0xab) */
#define TAB_VT       0x080f00c4u  /* its flash vtable: notify + 0x30 FUN_080a7c34, message handler + 0x34 FUN_080a8044 */
/* its vtable with the notify ours (euclid.c eu_tab_notify): stock's 16 words (14 slots, then the next table's 2 header
   words), a constant here (no J3 room); put in only while flash holds exactly these (a slot another part patched keeps
   stock's table, and stock's Seq tab) */
static const void *const tab_vt[16] = {
    (const void *)0x080a800du, (const void *)0x080b1659u, (const void *)0x080aeb1du, (const void *)0x080aebabu,
    (const void *)0x080a370du, (const void *)0x080a3315u, (const void *)0x080a370fu, (const void *)0x080a3711u,
    (const void *)0x080a3715u, (const void *)0x080a3317u, (const void *)0x080aeb5fu, (const void *)0x080a331bu,
    (const void *)eu_tab_notify, (const void *)0x080a8045u, 0, 0};
#define V_ROLL       0x38u
#define V_REF        0xb490u      /* the shown sequence's ref: {tag, id} */
#define V_EVENT      0xb8b2u      /* the knobs drive the Event page's steppers */
#define V_PADPICK    0x10188u     /* the Play Pad picker */
#define V_EVENT_BTN  0xb81cu      /* the header's Event button (its on state is V_EVENT, + 0x96) */
#define V_PAD_BTN    0xba10u      /* the header's Play Pad button (stock shows it for KEYS; it opens the picker) */
#define W_BOX        0x04u        /* i32 x, y, w, h (y counts up) */
#define W_HIDDEN     0x30u
#define R_REDRAW     0xa938u      /* the roll's own "redraw me" (its tick hands it on) */
#define MSG_KNOB     0x32u
#define COUNTS       400          /* encoder counts per detent */

/* sequencer side (engine) */
#define SEQ_PLAYING  0xc20u
#define SEQ_STEPMODE 0x5eu        /* Step Mode: the events are on a 960-per-step grid */
#define STEP_EVENT   960u
#define PAT_LIST     0x0cu
#define PAT_BASE     0x38u
#define EV_SIZE      0x18u
#define EV_START     0x04u
#define EV_ID        0x0cu
#define EV_VALUE     0x10u

/* palette entries (the themes recolour them; stock's shades as the mock-up) */
#define C_BG         0            /* black */
#define C_FRAME      17           /* grey 0x707070 */
#define C_SEL        15           /* white */
#define C_TEXT       3            /* text white */
#define C_FILL       26           /* teal 0x046b7a */
#define C_PLAY       5            /* cyan 0x09d7f5: the step playing */

struct ref { uint32_t tag; uint16_t id, _r; };
struct list { uint16_t *handles; uint32_t count, index, _r; uint8_t **pool; };

static const char mod_name[] = "MOD";
static const char *const mode_names[4] = {(const char *)0x080ce5f0u, (const char *)0x080ce5f8u,
                                          (const char *)0x080cafc0u, mod_name};

static struct stepmod *sm(void)
{
    uint8_t *j = j3_block_b2();
    return j ? (struct stepmod *)(j + J3_STEPMOD) : 0;
}

/* The block whose RAM vtable widget w (the piano view or its roll) carries: only stepmod_frame puts them there, from the
   block sm() found, whose address is written at boot only (j3.c j3_alloc; wavetable_b2.c wt_poll_b2 relies on the
   same). For the slots ours (reached only through that vtable): no sm() (about 36 instructions) a call. */
#define SM_OF(w, field) ((struct stepmod *)((uint8_t *)*(void *const *)(w) - __builtin_offsetof(struct stepmod, field)))

uint32_t stepmod_mask(void)
{
    struct stepmod *m = sm();
    return m ? m->mask : 0;
}

/* ---- bank 1's two calls (seqfix.c, bank 2 live) ---- */

#define SEQ_ID     0x18u                          /* the engine's sequence id: 0x10000 | row << 8 | col */
#define APP_CELLS  (0x24020088u + 0x1c00u)        /* the app's sequence cells: row x 0x370 + col x 0xb0 (+ layer x 0x2c) */

/* sm_mode: a cell's mode, read as it goes to the engine. store = one of its pattern stores. */
void sm_mode_b2(const uint8_t *store, uint32_t mode)
{
    struct stepmod *m = sm();
    uint32_t off = (uint32_t)store - APP_CELLS, row = off / 0x370u, col = off % 0x370u / 0xb0u;
    if (m && row < 4 && col < 4) {
        stepmod_mark(&m->mask, row * 4 + col, mode);
        eu_mode_sent(row, col, mode);             /* a EUCLID flag left on a cell that is no longer PADS goes */
        cca_seq(row * 4 + col);                   /* a load: its CC slots move their knobs, as the pads' */
        sf_sent(row * 4 + col);                   /* a .seq that waits does not land in a new project */
    }
}

/* seq_play, every block a sequence plays: stepmod.h stepmod_play, from ratchet_play.c rt_fast (one J3 lookup for both) */

/* ---- the source ---- */

static int playing(const uint8_t *seq)
{
    return seq[0x58] && seq[0x30] && !seq[0x60];   /* FUN_0805d8c4's own test before it calls the player */
}

/* the step `now` is in, and its value (-1: no usable timeline) */
static int step_at(uint8_t *seq, int64_t now, int *value)
{
    const uint8_t *pat = *(uint8_t *const *)(seq + SEQ_PLAYING);
    int64_t step = 0;
    *value = 0;
    if (!pat)
        return -1;
    fw_step_ticks(&step, seq);
    int64_t rel = now - *(const int64_t *)(pat + PAT_BASE);
    if (step < 1 || step > 0x3fffff || rel < 0 || rel > 0x7fffffff)
        return -1;
    /* in step mode (seq + 0x5e, Step Mode 0x88 on) the events sit 960 apart per step and the player scales them to
       the step's ticks (FUN_0805d1d8 at 0x0805d460); otherwise they are in ticks */
    uint32_t k = (uint32_t)rel / (uint32_t)step, u = seq[SEQ_STEPMODE] ? STEP_EVENT : (uint32_t)step, lo = k * u;
    const struct list *l = (const struct list *)(pat + PAT_LIST);
    const uint8_t *pool = *l->pool;
    uint32_t a = 0, b = l->count;
    while (a < b) {                                          /* first event starting at or after the step */
        uint32_t c = (a + b) >> 1;
        if (*(const uint32_t *)(pool + (l->handles[c] & 0x3fffu) * EV_SIZE + EV_START) < lo)
            a = c + 1;
        else
            b = c;
    }
    if (a < l->count) {
        const uint8_t *ev = pool + (l->handles[a] & 0x3fffu) * EV_SIZE;
        if (*(const uint32_t *)(ev + EV_START) - lo < u) {
            unsigned v = *(const uint16_t *)(ev + EV_VALUE);
            *value = v > STEPMOD_MAX ? (int)STEPMOD_MAX : (int)v;
        }
    }
    return (int)k;
}

int stepmod_value(unsigned n)
{
    struct stepmod *m = sm();
    if (!m || n - 1u >= STEPMOD_SEQS || !(m->mask >> (n - 1u) & 1u))
        return -1;
    uint8_t *seq = m->s[n - 1u].seq;
    int v, k;
    if (!seq || !playing(seq) || (k = step_at(seq, m->s[n - 1u].now, &v)) < 0)
        return -1;
    return (int)(((uint32_t)k & 0x7fffffu) << 8) | v;   /* the step's number above its value: seqsrc.c sees a new step */
}

/* ---- the editor ---- */

struct lane {
    struct ref ref;
    uint8_t *store;
    struct list *list;
    uint32_t unit, steps, layer, k;          /* k: the sequence's bit */
};

/* the shown sequence: 0 any other, 1 MOD (is_mod), 2 EUCLID; one look at the cell for both (the slots below run every
   frame on every roll) */
#define K_MOD 1
#define K_EU  2
static unsigned seq_kind(const uint8_t *view, const struct stepmod *m)
{
    unsigned id = *(const uint16_t *)(view + V_REF + 4) & 0xffu, row = id >> 4, col = id & 0xfu, k = row * 4 + col;
    if (row >= 4 || col >= 4)
        return 0;
    if (m->mask >> k & 1u)
        return K_MOD;
    return (EU_MASK(m) >> k & 1u) && eu_on(view) ? K_EU : 0;
}

static int eu_shown(const uint8_t *view, const struct stepmod *m)
{
    return seq_kind(view, m) == K_EU;
}

static int is_mod(const uint8_t *view, const struct stepmod *m)
{
    unsigned id = *(const uint16_t *)(view + V_REF + 4) & 0xffu, row = id >> 4, col = id & 0xfu;
    return row < 4 && col < 4 && (m->mask >> (row * 4 + col) & 1u);
}

static int lane_of(uint8_t *view, struct lane *ln)
{
    unsigned id = *(const uint16_t *)(view + V_REF + 4) & 0xffu;
    ln->ref.tag = REF_TAG;
    ln->ref.id = (uint16_t)(0x100u | id);
    ln->ref._r = 0;
    ln->k = (id >> 4) * 4 + (id & 0xfu);
    ln->layer = fw_get(fw_cell(APP, &ln->ref, 0), 0xc0) & 3u;
    ln->store = fw_cell(APP, &ln->ref, ln->layer);
    if (!ln->store)
        return 0;
    ln->list = (struct list *)(ln->store + 0x18);
    uint32_t count = fw_get(ln->store, 0x86), len = fw_get(ln->store, 0x85), beat = fw_get(ln->store, 0x88);
    if (count < 1 || count > 0x100 || len >= STEP_LENS)
        return 0;
    ln->unit = beat ? STEP_EVENT : (uint32_t)(STEP_TICKS[len] * 960.0f + 0.5f);   /* as the app's own note add */
    ln->steps = count;
    return ln->unit > 0;
}

/* the pattern's event in step k (pool index), or -1 */
static int find(const struct lane *ln, uint32_t k)
{
    const struct list *l = ln->list;
    const uint8_t *pool = *l->pool;
    uint32_t lo = k * ln->unit;
    for (uint32_t i = 0; i < l->count; i++) {
        uint32_t s = *(const uint32_t *)(pool + (l->handles[i] & 0x3fffu) * EV_SIZE + EV_START);
        if (s - lo < ln->unit)
            return (int)(l->handles[i] & 0x3fffu);
        if (s > lo)
            break;
    }
    return -1;
}

static int value_of(const struct lane *ln, uint32_t k)
{
    int i = find(ln, k);
    if (i < 0)
        return 0;
    unsigned v = *(const uint16_t *)(*ln->list->pool + (uint32_t)i * EV_SIZE + EV_VALUE);
    return v > STEPMOD_MAX ? (int)STEPMOD_MAX : (int)v;
}

static void redraw(uint8_t *view)
{
    view[V_ROLL + R_REDRAW] = 1;
}

/* ---- the changes the engine has not had yet (2.6) ----
   J3 + J3_EUCLID + J3_EUCLID_BYTES - STEPMOD_SMQ_BYTES (the end of euclid.c's slot, zeroed at boot): the steps changed
   since the engine last got the lane m->sync_id / m->sync_layer, and the ids of the events removed meanwhile */
#define SMQ_DEL      32u          /* a move erasing up to 64 steps stays within 32 posts a frame */
#define SMQ_FRAME    32u          /* posts a frame: FUN_08051788 waits while more than 32 are pending */
struct smq {
    uint32_t unit;                /* the lane's step in event ticks when the changes were made */
    uint32_t steps[8];            /* bit k: step k changed */
    uint32_t del[SMQ_DEL];        /* removed events' ids */
    uint8_t ndel;
    uint8_t posted;               /* removals posted at once since the last frame (no room above): this frame's budget */
    uint8_t _r[2];
};
_Static_assert(sizeof(struct smq) <= STEPMOD_SMQ_BYTES, "struct smq outgrew STEPMOD_SMQ_BYTES");
typedef void (*evset_fn)(uint8_t *engine, uint32_t seq, const void *event, uint32_t x, unsigned layer);
typedef void (*evdel_fn)(uint8_t *engine, uint32_t seq, uint32_t id, unsigned layer);
#define fw_ev_set    ((evset_fn)FN(0x0804c798))   /* kind 1: add, or update by id (the roll's add @0x080980ca) */
#define fw_ev_del    ((evdel_fn)FN(0x0804c7e8))   /* kind 2: by id (the roll's delete @0x0809817c); id 0 = every event */
#define SM_ENGINE    ((uint8_t *)0x2400a9c0u)     /* the engine object stock passes (FUN_080985a0's literal) */
#define SM_APP_X     (*(const volatile uint32_t *)(0x24020088u + 0x8cbcu))   /* the app word stock passes with an event */

static struct smq *smq(struct stepmod *m)
{
    return (struct smq *)((uint8_t *)m - J3_STEPMOD + J3_EUCLID + J3_EUCLID_BYTES - STEPMOD_SMQ_BYTES);
}

static uint32_t eng_id(unsigned sid)              /* cell id 0x100 | row << 4 | col -> 0x10000 | row << 8 | col */
{
    return (sid & 0xfu) | (sid >> 8 & 0x1fu) << 16 | (sid >> 4 & 0xfu) << 8;
}

/* the cell's engine sequence object, if it is playing (the player's own test) */
static uint8_t *live_seq(const struct stepmod *m, unsigned sid)
{
    unsigned k = (sid >> 4 & 0xfu) * 4u + (sid & 0xfu);
    uint8_t *seq = (sid >> 4 & 0xfu) < 4u && (sid & 0xfu) < 4u ? m->s[k].seq : 0;
    return seq && *(const uint32_t *)(seq + 0x18) == eng_id(sid) && seq[0x58] && seq[0x30] && !seq[0x60] ? seq : 0;
}

/* the engine gets the pending changes: a playing sequence one post each, at most `budget` (the rest stays pending);
   any other the lane again (stock's path; it was the only one up to 2.5). The lane's step changed meanwhile (a Step
   Len edit): the lane again too. */
static void flush(struct stepmod *m, unsigned budget)
{
    struct smq *q = smq(m);
    struct ref r = {REF_TAG, m->sync_id, 0};
    unsigned layer = m->sync_layer;
    uint8_t *store = live_seq(m, r.id) ? fw_cell(APP, &r, layer) : 0;
    struct lane ln;
    ln.unit = 0;
    if (store) {
        uint32_t len = fw_get(store, 0x85), beat = fw_get(store, 0x88);
        ln.unit = beat ? STEP_EVENT : len < STEP_LENS ? (uint32_t)(STEP_TICKS[len] * 960.0f + 0.5f) : 0u;
        ln.list = (struct list *)(store + 0x18);
    }
    if (!ln.unit || ln.unit != q->unit) {
        m->sync_id = 0;
        fw_sync(APP, &r, layer);                      /* the engine gets the edited pattern, as stock's edits do */
    } else {
        uint32_t seq = eng_id(r.id);
        while (q->ndel && budget) {
            fw_ev_del(SM_ENGINE, seq, q->del[--q->ndel], layer);
            budget--;
        }
        unsigned bits = 0;                            /* the changed steps, up to 5 (no libgcc popcount here) */
        for (unsigned w = 0; w < 8u; w++)
            for (uint32_t x = q->steps[w]; x && bits <= 4u; x &= x - 1u)
                bits++;
        const uint8_t *pool = *ln.list->pool;
        if (bits <= 4u) {                             /* a few steps: each one's event (find) */
            for (uint32_t w = 0; w < 8u; w++)
                while (q->steps[w]) {
                    if (!budget)
                        return;                       /* the rest on the next frame */
                    uint32_t b = (uint32_t)__builtin_ctz(q->steps[w]);
                    q->steps[w] &= q->steps[w] - 1u;
                    int i = find(&ln, w * 32u + b);
                    if (i >= 0) {
                        fw_ev_set(SM_ENGINE, seq, pool + (uint32_t)i * EV_SIZE, SM_APP_X, layer);
                        budget--;
                    }
                }
        } else {                                      /* many: the layer once, in its order (a step's first event) */
            for (uint32_t i = 0; i < ln.list->count; i++) {
                const uint8_t *ev = pool + (ln.list->handles[i] & 0x3fffu) * EV_SIZE;
                uint32_t k = *(const uint32_t *)(ev + EV_START) / ln.unit;
                if (k >= 256u || !(q->steps[k >> 5] >> (k & 31u) & 1u))
                    continue;
                if (!budget)
                    return;                           /* the rest on the next frame */
                q->steps[k >> 5] &= ~(1u << (k & 31u));
                fw_ev_set(SM_ENGINE, seq, ev, SM_APP_X, layer);
                budget--;
            }
        }
        if (q->ndel)
            return;
        m->sync_id = 0;                               /* every change posted (a changed step with no event: its delete) */
    }
    q->ndel = 0;
    for (unsigned w = 0; w < 8u; w++)
        q->steps[w] = 0;
}

static void set_value(struct stepmod *m, uint8_t *view, const struct lane *ln, uint32_t k, int v)
{
    if (k >= ln->steps)
        return;
    if (v < 0)
        v = 0;
    if (v > (int)STEPMOD_MAX)
        v = STEPMOD_MAX;
    int i = find(ln, k);
    uint8_t *pool = *ln->list->pool;
    uint32_t gone = 0;
    struct smq *q = smq(m);
    if (m->sync_id && (m->sync_id != ln->ref.id || m->sync_layer != ln->layer || q->unit != ln->unit))
        flush(m, ~0u);                                /* another lane's changes: theirs go first, whole */
    if (i >= 0) {
        uint8_t *ev = pool + (uint32_t)i * EV_SIZE;
        if (*(uint16_t *)(ev + EV_VALUE) == v)
            return;
        if (v)
            *(uint16_t *)(ev + EV_VALUE) = (uint16_t)v;
        else {
            gone = *(const uint32_t *)(ev + EV_ID);
            fw_list_del(ln->list, gone);                               /* 0 = empty: no event */
        }
    } else {
        if (!v)
            return;
        uint32_t ev[6] = {1u, k * ln->unit, ln->unit, 0u, (uint32_t)v | 100u << 16, 0u};
        fw_list_set(ln->list, ev);                                     /* a note event, as the roll makes them */
        fw_renum(ln->list, APP + APP_IDS, 0);                          /* its id, from the app's counter */
    }
    m->sync_id = ln->ref.id;
    m->sync_layer = (uint8_t)ln->layer;
    q->unit = ln->unit;
    if (!gone)
        q->steps[k >> 5] |= 1u << (k & 31u);
    else if (q->ndel < SMQ_DEL)
        q->del[q->ndel++] = gone;
    else {
        fw_ev_del(SM_ENGINE, eng_id(ln->ref.id), gone, ln->layer);   /* no room: this one at once, out of this */
        if (q->posted < 255u)                                         /* frame's budget */
            q->posted++;
    }
    m->ver++;
    APP[APP_DIRTY] = 1;
    redraw(view);
}

/* the lane's geometry inside the roll's box */
struct geo { int32_t x, y, w, h, cw; };
#define HEAD 12              /* above the lane: "Step 5: 127" */
#define FOOT 12              /* below it: step numbers, the playhead mark */

static void geo_of(const uint8_t *roll, uint32_t steps, struct geo *g)
{
    const int32_t *box = (const int32_t *)(roll + W_BOX);
    g->cw = (box[2] - 4) / (int32_t)steps;
    if (g->cw < 1)
        g->cw = 1;
    g->x = box[0] + (box[2] - g->cw * (int32_t)steps) / 2;
    g->y = box[1] + FOOT;
    g->h = box[3] - FOOT - HEAD;
    g->w = g->cw * (int32_t)steps;
}

static void rect(uint32_t ctx, int32_t x, int32_t y, int32_t w, int32_t h, int c)
{
    if (w > 0 && h > 0) {
        int32_t r[4] = {x, y, w, h};
        fw_fill(r, c, ctx);
    }
}

static int play_step(const struct stepmod *m, const struct lane *ln)
{
    uint8_t *seq = m->s[ln->k].seq;
    int v;
    if (!seq || !playing(seq))
        return -1;
    int k = step_at(seq, m->s[ln->k].now, &v);
    return k < 0 ? -1 : k % (int)ln->steps;
}

static void draw_lane(struct stepmod *m, uint8_t *view, uint8_t *roll, uint32_t ctx)
{
    struct lane ln;
    const int32_t *box = (const int32_t *)(roll + W_BOX);
    rect(ctx, box[0], box[1], box[2], box[3], C_BG);
    if (!lane_of(view, &ln))
        return;
    struct geo g;
    geo_of(roll, ln.steps, &g);
    if (m->sel >= (int32_t)ln.steps || m->sel < 0)
        m->sel = 0;
    int ph = play_step(m, &ln);
    int gap = g.cw >= 4, frame = g.cw >= 3;
    for (uint32_t k = 0; k < ln.steps; k++) {
        int32_t x = g.x + (int32_t)k * g.cw, w = g.cw - gap;
        int v = value_of(&ln, k);
        if (frame) {
            int c = (int32_t)k == m->sel ? C_SEL : C_FRAME;   /* the selected step: white, the same 1 px */
            rect(ctx, x, g.y, w, 1, c);
            rect(ctx, x, g.y + g.h - 1, w, 1, c);
            rect(ctx, x, g.y, 1, g.h, c);
            rect(ctx, x + w - 1, g.y, 1, g.h, c);
        }
        int in = frame ? 1 : 0, ih = g.h - 2 * in;
        int32_t bh = (ih * v + (int)STEPMOD_MAX / 2) / (int)STEPMOD_MAX;
        rect(ctx, x + in, g.y + in, w - 2 * in, bh, (int)k == ph ? C_PLAY : C_FILL);
        if ((int)k == ph)
            rect(ctx, x + in, g.y - 3, w - 2 * in, 2, C_PLAY);         /* the playhead, under its step */
        if (g.cw >= 14 || (g.cw >= 7 && k % 4 == 0)) {
            char t[4];
            fw_fmt(t, sizeof t, FMT_D, (int)k + 1);
            int32_t r[4] = {x, box[1], 0x18, 8};
            fw_text(t, r, (int32_t)k == m->sel ? C_SEL : C_FRAME, ctx);
        }
    }
    char t[24];
    fw_fmt(t, sizeof t, "Step %d: %d", (int)m->sel + 1, value_of(&ln, (uint32_t)m->sel));
    int32_t r[4] = {box[0] + 2, box[1] + box[3] - HEAD + 2, 0x80, 8};
    fw_text(t, r, C_TEXT, ctx);
    m->drawn = m->ver;
    m->shown = ph;
}

/* ---- ratchets on the PADS / KEYS / MIDI roll ---- */

#define R_LIST     0xa094u        /* the roll's shown notes: their widgets' indices */
#define R_COUNT    0xa894u        /* ... how many (the list holds 512) */
#define R_SELI     0xa088u        /* ... the selected one's place in it */
#define R_LEN      0xa898u        /* stock's length stepper: {i64 acc, i32 counts per value, ...} */
#define R_GRID     0xae80u        /* 1 = Step Mode: the note widgets' start / length in steps */
#define R_NOTES    512u
#define NW_BASE    0x34u          /* note widget k: roll + k x 0x50 + 0x34 (vtable 0x080f139c, draw FUN_080bc944: one fill
                                     of its box, when dc[0] is set and the widget is not hidden) */
#define NW_SIZE    0x50u
#define NW_LEN     0x38u          /* its length in steps (Step Mode) */
#define NW_ID      0x48u          /* its event's id */
#define C_SPLIT    1              /* the roll's background */
#define ENGINE     ((uint8_t *)0x2400a9c0u)
typedef void (*engine_event_fn)(uint8_t *engine, uint32_t seq, const void *event, uint32_t zero, unsigned layer);
#define fw_engine_event ((engine_event_fn)FN(0x0804c798))   /* one note to the engine's copy, by id (rotate.c) */

/* J3 + J3_RTUI (zeroed at boot): the knob's counts and the shown layer's ratcheted notes, found again at every
   refresh (0x66) and edit here. The draw reads each note's word live and skips a widget that holds another note. */
#define RTU_MAX 124
struct rtui {
    uint16_t n;                   /* notes in e[] */
    uint8_t f64, _r;              /* the shown sequence's Step Len is 1/64 */
    int32_t acc;                  /* knob counts not yet a detent */
    uint32_t sel;                 /* the note (event id) they were turned on */
    const struct list *list;      /* the layer e[] indexes */
    struct { uint16_t w, h; } e[RTU_MAX];   /* a note widget's index, its event's pool index */
};
_Static_assert(sizeof(struct rtui) <= J3_RTUI_BYTES, "struct rtui outgrew its J3 slot");

static struct rtui *rtu(const struct stepmod *m)
{
    return (struct rtui *)((uint8_t *)m - J3_STEPMOD + J3_RTUI);
}

static uint8_t *nw_at(uint8_t *roll, uint32_t k)
{
    return roll + k * NW_SIZE + NW_BASE;
}

static uint32_t ev_word(const uint8_t *ev, unsigned off)
{
    return *(const uint32_t *)(ev + off);
}

static void roll_draw(uint8_t *roll, const uint8_t *dc);
static void roll_draw_rt(uint8_t *roll, const uint8_t *dc);

/* the roll's draw slot: 2.5's own while no ratcheted note is cached (not one instruction more a frame) */
static void rt_slot(struct stepmod *m)
{
    m->roll_vt[1] = rtu(m)->n ? (const void *)roll_draw_rt : (const void *)roll_draw;
}

static void rt_find(struct stepmod *m, uint8_t *view)
{
    struct rtui *t = rtu(m);
    struct lane ln;
    t->n = 0;
    if (!lane_of(view, &ln))
        return;
    uint8_t *roll = view + V_ROLL;
    const uint32_t *shown = (const uint32_t *)(roll + R_LIST);
    const struct list *l = ln.list;
    const uint8_t *pool = *l->pool;
    uint32_t cnt = *(const uint32_t *)(roll + R_COUNT), j = 0;
    t->list = l;
    t->f64 = rt_step_1_64(fw_get(ln.store, 0x85));
    if (cnt > R_NOTES)
        return;
    for (uint32_t i = 0; i < l->count && t->n < RTU_MAX; i++) {
        uint32_t h = l->handles[i] & 0x3fffu;
        const uint8_t *ev = pool + h * EV_SIZE;
        if (rt_hits(ev_word(ev, RT_FIELD), 0) < 2)
            continue;
        uint32_t id = ev_word(ev, EV_ID);
        for (uint32_t k = 0; k < cnt; k++) {          /* from the last match on: the widgets follow the list */
            uint32_t w = shown[j];
            j = j + 1 < cnt ? j + 1 : 0;
            if (w < R_NOTES && ev_word(nw_at(roll, w), NW_ID) == id) {
                t->e[t->n].w = (uint16_t)w;
                t->e[t->n].h = (uint16_t)h;
                t->n++;
                break;
            }
        }
    }
}

/* one separator: n pixels down from p, four a turn */
__attribute__((noinline)) static void column(uint8_t *p, int32_t sw, int32_t n)
{
    uint8_t *end = p + (n >> 2) * (sw << 2);
    int32_t s3 = 3 * sw;
    while (p != end) {
        p[0] = C_SPLIT;
        p[sw] = C_SPLIT;
        p[2 * sw] = C_SPLIT;
        p[s3] = C_SPLIT;
        p += sw << 2;
    }
    for (n &= 3; n; n--, p += sw)
        *p = C_SPLIT;
}

__attribute__((noinline)) static void rt_scan(struct stepmod *m, uint8_t *view)
{
    rt_find(m, view);
    rt_slot(m);
}

/* after stock's roll: r - 1 columns in the background inside each ratcheted block, at x + k x w / r, r halved until
   every hit keeps 1 px; only for a box wholly on the surface (stock's fill then covers exactly that box) */
__attribute__((noinline)) static void rt_draw(const struct rtui *t, uint8_t *roll, const uint8_t *dc)
{
    const uint8_t *sf = *(const uint8_t *const *)(dc + 4);
    if (sf[8] != 5 || sf[9] != 1)
        return;
    uint8_t *buf = *(uint8_t *const *)sf;
    int32_t sw = *(const uint16_t *)(sf + 4), sh = *(const uint16_t *)(sf + 6);
    const uint8_t *pool = *t->list->pool;
    for (unsigned i = 0; i < t->n; i++) {
        const uint8_t *w = nw_at(roll, t->e[i].w), *ev = pool + t->e[i].h * EV_SIZE;
        if (w[W_HIDDEN] || ev_word(w, NW_ID) != ev_word(ev, EV_ID))
            continue;
        unsigned r = rt_hits(ev_word(ev, RT_FIELD), t->f64);
        const int32_t *b = (const int32_t *)(w + W_BOX);
        int32_t x = b[0], y = b[1], bw = b[2], bh = b[3];
        if (x < 0 || y < 0 || bw < 1 || bh < 1 || x + bw > sw || y + bh > sh)
            continue;
        while (r > 1 && bw < 2 * (int32_t)r - 1)
            r >>= 1;
        unsigned s = (unsigned)__builtin_ctz(r);
        uint8_t *top = buf + (sh - y - bh) * sw + x;  /* y counts up: the box's top row */
        for (unsigned k = 1; k < r; k++)
            column(top + ((k * (uint32_t)bw) >> s), sw, bh);
    }
}

/* the pool index of the list's event `id`, or -1 */
static int ev_by_id(const struct list *l, uint32_t id)
{
    const uint8_t *pool = *l->pool;
    for (uint32_t i = 0; i < l->count; i++) {
        uint32_t h = l->handles[i] & 0x3fffu;
        if (ev_word(pool + h * EV_SIZE, EV_ID) == id)
            return (int)h;
    }
    return -1;
}

/* the top-right knob, Event page off: 1 = the counts were the ratchet zone's (Step Mode, the selected note one step
   long: down from x1, or a ratcheted note), 0 = stock's length */
__attribute__((noinline)) static int rt_knob(struct stepmod *m, uint8_t *view, int counts)
{
    struct rtui *t = rtu(m);
    uint8_t *roll = view + V_ROLL;
    uint32_t cnt = *(const uint32_t *)(roll + R_COUNT), sel = *(const uint32_t *)(roll + R_SELI), id = 0, k = 0;
    int h = -1;
    struct lane ln;
    if (*(const int32_t *)(roll + R_GRID) == 1 && sel < cnt && cnt <= R_NOTES
        && (k = ((const uint32_t *)(roll + R_LIST))[sel]) < R_NOTES
        && *(const int32_t *)(nw_at(roll, k) + NW_LEN) <= 1 && lane_of(view, &ln))
        h = ev_by_id(ln.list, id = ev_word(nw_at(roll, k), NW_ID));
    if (id != t->sel || h < 0) {
        t->acc = 0;                                   /* another note: the leftover counts go */
        t->sel = id;
    }
    if (h < 0)
        return 0;
    uint8_t *ev = *ln.list->pool + (uint32_t)h * EV_SIZE;
    int f64 = rt_step_1_64(fw_get(ln.store, 0x85)), top = f64 ? 2 : 3;
    int c = __builtin_ctz(rt_hits(ev_word(ev, RT_FIELD), f64));
    if (counts >= 0 && !c) {
        t->acc = 0;
        return 0;                                     /* x1 turned up: stock's length (2 steps) */
    }
    int32_t cpd = *(const int32_t *)(roll + R_LEN + 8);   /* stock's counts per detent there (400) */
    if (cpd < 1)
        cpd = COUNTS;
    int acc = t->acc + counts, d = acc / cpd;
    t->acc = acc - d * cpd;
    if (d) {
        int nc = c - d;
        nc = nc < 0 ? 0 : nc > top ? top : nc;
        if (nc != c) {
            *(uint32_t *)(ev + RT_FIELD) = nc ? 1u << nc : 0u;
            uint32_t sid = ln.ref.id;
            fw_engine_event(ENGINE, (sid & 0xfu) | (sid >> 8 & 0x1fu) << 16 | (sid >> 4 & 0xfu) << 8, ev, 0, ln.layer);
            APP[APP_DIRTY] = 1;
            unsigned i = 0;
            while (i < t->n && (t->e[i].w != k || t->e[i].h != h))
                i++;
            if (t->list != ln.list)
                rt_scan(m, view);                     /* the cache is another layer's: found again */
            else if (i == t->n && t->n < RTU_MAX) {
                t->e[i].w = (uint16_t)k;              /* a note the draw does not know yet */
                t->e[i].h = (uint16_t)h;
                t->n++;
                rt_slot(m);
            }
            redraw(view);
        }
        if (!nc)
            t->acc = 0;
    }
    return 1;
}

static void roll_draw(uint8_t *roll, const uint8_t *dc)
{
    struct stepmod *m = SM_OF(roll, roll_vt);
    uint8_t *view = roll - V_ROLL;
    unsigned kind = m ? seq_kind(view, m) : 0;
    if (kind == K_EU) {
        eu_roll_draw(view);
        return;
    }
    if (kind == K_MOD) {
        draw_lane(m, view, roll, *(const uint32_t *)(dc + 4));
        return;
    }
    ((draw_fn)((const uint32_t *)ROLL_VT)[1])(roll, dc);
}

/* the slot while the shown layer has ratcheted notes (rt_slot): stock's roll, then the separators (its notes are the
   last thing it draws). A EUCLID or MOD sequence shown since (its refresh is not ours): the cache goes, 2.5's slot. */
static void roll_draw_rt(uint8_t *roll, const uint8_t *dc)
{
    struct stepmod *m = SM_OF(roll, roll_vt);
    if (!m || seq_kind(roll - V_ROLL, m)) {
        if (m) {
            rtu(m)->n = 0;
            rt_slot(m);
        }
        roll_draw(roll, dc);
        return;
    }
    ((draw_fn)((const uint32_t *)ROLL_VT)[1])(roll, dc);
    if (rtu(m)->n && dc[0])
        rt_draw(rtu(m), roll, dc);
}

/* ---- G4 (2.7): the PADS / KEYS / MIDI roll's full pass only when what it shows changed ----
   Stock's view tick FUN_080c17e0 stores 1 in roll + 0xa938 every frame (strb @0x080c183e) and the roll's tick ORs it
   into the frame's full flag (@0x080bd1de): the whole screen is drawn again every frame, stopped or playing. Every
   OTHER "redraw me" stays: the byte as the view's tick found it (view_tick, before stock's store: a request since the
   roll's last tick: stepmod.c redraw, pianofold.c, stock's own), the note widgets' own flags (+ 0x4c, their tick),
   every other widget's flags, the holder's (screen switch, theme). The full pass draws layer 0 (FUN_0808b2d0: FUN_0808f7e8(surface, 0)), which the
   LTDC keeps showing until the next one (its two buffers flip only at a conversion, FUN_08041ba4), so a frame without
   it shows exactly what a full pass would have drawn again as long as nothing it reads changed. The partial pass
   (layer 1: the playhead and cursor columns, FUN_080bc974's dc[1] branch) runs exactly when stock runs it.
   roll_sig: every input of the roll's full draw, read after stock's tick (a fling's scroll lands in the same frame):
   the roll's box and hidden byte; its own state words from + 0xa038 to the view's ref (+ 0xb458: rows, steps, scroll,
   row / step bounds, zoom, Step Mode, Pads, fold and its list, the selection), the playhead step + 0xa034 (the partial
   pass's) and the touch / fling state + 0xadc8..0xae67 (a fling's speed decays every frame) left out; each child's vtable and hidden byte and, shown, its box, selected byte (+ 0x32) and children; the
   ratchet marks' inputs (rt_draw: the cache and each cached event's id and hit word); the key strip's slice numbers'
   inputs (pianoslice.c: the Play Pad, MIDI, the pad's mode and slice count); the view's words from its ref to its
   header (+ 0xb490..0xb4a3: the shown sequence, the Play Pad). Theme changes come with the holder's own full redraw
   (theme.c). Stock's full pass every frame, as before, while any of the view's own widgets but the roll and the
   header is shown (the Event page, EDIT's menu, the mode list, the third menu, both pickers: they exist only on this
   view, whose every-frame pass they may rely on; roll_sig returns 0), and on the first frame the roll is ticked after
   a frame it was not (another screen: stepmod_frame hands g4_cur, 0 unless the roll's tick stored one, to g4_prev). */
#define R_SIG_LO   0xa038u
#define R_SIG_HI   0xb458u        /* view + 0xb490: the shown sequence's ref, the roll's end */
#define R_TOUCH_LO 0xadc8u        /* left out: the touch and fling state (+ 0xadcc fling, + 0xae14 its speed, which */
#define R_TOUCH_HI 0xae68u        /* decays every frame of a fling, + 0xae24 state, + 0xae30..0xae5c points): the draw
                                     reads only the scroll it lands in (+ 0xa93c / + 0xa940, hashed) */
#define V_PAD      0xb49cu        /* pianoslice.c: the Play Pad (u16) */
#define V_HEAD     0xb4a4u        /* the header (vtable 0x080f1864), the view's first child */
#define V_MIDI     0xf5e1u
#define W_SEL      0x32u
#define W_KIDS     0x1cu
#define W_NEXT     0x24u
#define P_MODE     0x8bu
#define CELL_SLICES 0x2cu
typedef uint8_t *(*pcell_fn)(uint8_t *app, const void *ref);
#define fw_pad_cell ((pcell_fn)FN(0x08098d0c))

#define SIG_K 0x01000193u

static uint32_t mix(uint32_t h, uint32_t w)
{
    return h * SIG_K + w;                             /* one multiply-add: a different h or w, a different result */
}

/* mix over the words [p, end), four a turn (both spans are whole groups of four) */
static uint32_t mix_span(uint32_t h, const uint32_t *p, const uint32_t *end)
{
    uint32_t k = SIG_K;
    __asm__("1: ldmia %[p]!, {r4, r5, r6, r7}\n"
            "   mla %[h], %[h], %[k], r4\n"
            "   mla %[h], %[h], %[k], r5\n"
            "   mla %[h], %[h], %[k], r6\n"
            "   mla %[h], %[h], %[k], r7\n"
            "   cmp %[p], %[e]\n"
            "   bcc 1b\n"
            : [h] "+r"(h), [p] "+r"(p)
            : [e] "r"(end), [k] "r"(k), "m"(*(const uint32_t(*)[0x400])p)
            : "r4", "r5", "r6", "r7", "cc");
    return h;
}

__attribute__((noinline)) static uint32_t roll_sig(const struct stepmod *m, uint8_t *view, uint8_t *roll)
{
    for (const uint8_t *c = *(uint8_t *const *)(view + W_KIDS); c; c = *(uint8_t *const *)(c + W_NEXT))
        if (!c[W_HIDDEN] && c != roll && c != view + V_HEAD)
            return 0;                                 /* a panel, menu or picker shown: every frame, as stock */
    uint32_t h = 0x811c9dc5u;
    const uint32_t *b = (const uint32_t *)(roll + W_BOX);
    h = mix(mix(mix(mix(mix(h, b[0]), b[1]), b[2]), b[3]), roll[W_HIDDEN]);
    const uint32_t *v = (const uint32_t *)(view + V_REF);
    h = mix(mix(mix(mix(mix(h, v[0]), v[1]), v[2]), v[3]), v[4]);
    h = mix_span(h, (const uint32_t *)(roll + R_SIG_LO), (const uint32_t *)(roll + R_TOUCH_LO));
    h = mix_span(h, (const uint32_t *)(roll + R_TOUCH_HI), (const uint32_t *)(roll + R_SIG_HI));
    for (const uint8_t *c = *(uint8_t *const *)(roll + W_KIDS); c; c = *(uint8_t *const *)(c + W_NEXT)) {
        h = mix(h, *(const uint32_t *)c ^ c[W_HIDDEN]);
        if (!c[W_HIDDEN]) {
            const uint32_t *cb = (const uint32_t *)(c + W_BOX);
            h = mix(mix(mix(mix(mix(h, cb[0]), cb[1]), cb[2]), cb[3]), c[W_SEL] ^ *(const uint32_t *)(c + W_KIDS));
        }
    }
    const struct rtui *t = rtu(m);                    /* rt_draw's own inputs */
    h = mix(mix(h, t->n | (uint32_t)t->f64 << 16), (uint32_t)t->list);
    if (t->n && t->list) {
        const uint8_t *pool = *t->list->pool;
        for (unsigned i = 0; i < t->n && i < RTU_MAX; i++) {
            const uint8_t *ev = pool + t->e[i].h * EV_SIZE;
            h = mix(mix(h, t->e[i].w | (uint32_t)t->e[i].h << 16), ev_word(ev, RT_FIELD) ^ ev_word(ev, EV_ID) * 0x9e3779b1u);
        }
    }
    unsigned pad = *(const uint16_t *)(view + V_PAD);  /* pianoslice.c's own inputs */
    h = mix(h, pad | (uint32_t)view[V_MIDI] << 16);
    if (!roll[0xae74] && !view[V_MIDI] && (pad & 0xffu) >> 4 <= 3 && (pad & 0xfu) <= 3) {
        struct ref r = {REF_TAG, (uint16_t)pad, 0};
        const uint8_t *cell = fw_pad_cell(APP, &r);
        if (cell)
            h = mix(mix(h, fw_get(cell, P_MODE)), *(const uint32_t *)(cell + CELL_SLICES));
    }
    return h | 1u;                                    /* never 0: 0 = not drawn yet */
}

/* the piano view's tick (its slot 0, RAM vtable): a "redraw me" the roll got since its last tick, before stock's view
   tick FUN_080c17e0 stores 1 there again (@0x080c183e) */
static void view_tick(uint8_t *view, uint8_t *dirty)
{
    SM_OF(view, view_vt)->g4_req |= view[V_ROLL + R_REDRAW];
    ((tick_fn)((const uint32_t *)VIEW_VT)[0])(view, dirty);
}

static void roll_tick(uint8_t *roll, uint8_t *dirty)
{
    struct stepmod *m = SM_OF(roll, roll_vt);
    uint8_t *view = roll - V_ROLL;
    unsigned kind = m ? seq_kind(view, m) : 0;
    if (kind == K_EU) {
        roll[R_REDRAW] = 0;                           /* stock's view tick asks for the whole roll every frame */
        ((tick_fn)((const uint32_t *)ROLL_VT)[0])(roll, dirty);
        eu_roll_tick(view, dirty);                    /* EUCLID: only when what it shows changed (G4: g4_cur stays 0,
                                                         so the first PADS / KEYS / MIDI frame after it is drawn whole) */
        return;
    }
    if (!kind && m && *(const void *const *)view == (const void *)m->view_vt) {
        roll[R_REDRAW] = m->g4_req;                   /* G4: every request but the view tick's own */
        m->g4_req = 0;
        ((tick_fn)((const uint32_t *)ROLL_VT)[0])(roll, dirty);
        uint32_t sig = roll_sig(m, view, roll);
        if (!sig || sig != m->g4_prev)
            dirty[0] = 1;
        m->g4_cur = sig;                              /* what the layer shows after this frame: drawn now or still */
    } else                                            /* MOD (its own lane), or a view not ours: as before (g4_cur
                                                         stays 0) */
        ((tick_fn)((const uint32_t *)ROLL_VT)[0])(roll, dirty);
    struct lane ln;
    if (kind == K_MOD && lane_of(view, &ln) && (play_step(m, &ln) != m->shown || m->drawn != m->ver))
        dirty[0] = dirty[1] = 1;                          /* the playhead moved, a value or the selection changed: both
                                                             LTDC layers (the partial pass draws the top one, opaque) */
}

static int step_x(const uint8_t *roll, const struct lane *ln, int32_t x)
{
    struct geo g;
    geo_of(roll, ln->steps, &g);
    int k = (x - g.x) / g.cw;
    if (x < g.x)
        k = 0;
    return k >= (int)ln->steps ? (int)ln->steps - 1 : k;
}

static int value_y(const uint8_t *roll, const struct lane *ln, int32_t y)
{
    struct geo g;
    geo_of(roll, ln->steps, &g);
    int h = g.h - 2;
    return h > 0 ? ((y - g.y - 1) * (int)STEPMOD_MAX + h / 2) / h : 0;
}

static void roll_down(uint8_t *roll, const int32_t *pt, int fid)
{
    struct stepmod *m = sm();
    uint8_t *view = roll - V_ROLL;
    struct lane ln;
    if (m && eu_shown(view, m)) {
        eu_roll_down(view, pt);                      /* a tap: no drag */
        return;
    }
    if (!m || !is_mod(view, m)) {
        ((touch_fn)((const uint32_t *)ROLL_VT)[4])(roll, pt, fid);
        return;
    }
    if (!lane_of(view, &ln) || m->fid)
        return;
    m->fid = fid + 1;
    m->last = m->sel = step_x(roll, &ln, pt[0]);
    m->ver++;                                        /* the selection: drawn again */
    set_value(m, view, &ln, (uint32_t)m->sel, value_y(roll, &ln, pt[1]));
    redraw(view);
}

static void roll_move(uint8_t *roll, const int32_t *pt, int fid)
{
    struct stepmod *m = sm();
    uint8_t *view = roll - V_ROLL;
    struct lane ln;
    if (m && eu_shown(view, m))
        return;
    if (!m || !is_mod(view, m)) {
        ((touch_fn)((const uint32_t *)ROLL_VT)[5])(roll, pt, fid);
        return;
    }
    if (m->fid != fid + 1 || !lane_of(view, &ln))
        return;
    int k = step_x(roll, &ln, pt[0]), v = value_y(roll, &ln, pt[1]);
    int a = m->last < 0 ? k : m->last, d = k > a ? 1 : -1;
    for (int i = a;; i += d) {                       /* every step crossed since the last move: drawn */
        set_value(m, view, &ln, (uint32_t)i, v);
        if (i == k)
            break;
    }
    if (k != m->sel) {
        m->ver++;
        redraw(view);
    }
    m->last = m->sel = k;
}

static void roll_up(uint8_t *roll, const int32_t *pt, int fid)
{
    struct stepmod *m = sm();
    uint8_t *view = roll - V_ROLL;
    if (m && eu_shown(view, m))
        return;
    if (!m || !is_mod(view, m)) {
        ((touch_fn)((const uint32_t *)ROLL_VT)[6])(roll, pt, fid);
        return;
    }
    if (m->fid == fid + 1)
        m->fid = 0, m->last = -1;
}

static void hide(uint8_t *w, unsigned v)
{
    if (w[W_HIDDEN] != v)
        fw_hide(w, v);
}

static int view_msg(uint8_t *view, const uint16_t *msg)
{
    struct stepmod *m = sm();
    msg_fn stock = (msg_fn)((const uint32_t *)VIEW_VT)[13];
    if (m && eu_shown(view, m))
        return eu_view_msg(view, msg, stock);
    if (!m || !is_mod(view, m)) {
        if (m && msg[0] == MSG_KNOB && msg[6] == 2 && !view[V_EVENT] && rt_knob(m, view, (int16_t)msg[8]))
            return 0;                                  /* the ratchet zone: stock's length never sees those counts */
        int r = stock(view, msg);
        hide(view + V_EVENT_BTN, 0);                   /* stock never hides it: back after a MOD sequence */
        if (m && msg[0] == 0x66) {
            eu_plain(view);                            /* ... and the header's rects after a EUCLID one (a refresh
                                                          always follows the change of sequence or mode) */
            rt_scan(m, view);                          /* the notes stock has just laid out again */
        }
        return r;
    }
    if (msg[0] == MSG_KNOB && !view[V_EVENT]) {
        struct lane ln;
        unsigned knob = msg[6];
        if (!lane_of(view, &ln) || (knob != 0 && knob != 3))
            return 0;                                  /* pitch / velocity / length: nothing to turn in MOD */
        int acc = m->acc + (int16_t)msg[8], d = acc / COUNTS;
        m->acc = acc - d * COUNTS;
        if (!d)
            return 0;
        if (knob == 0) {
            int s = m->sel + d;
            m->sel = s < 0 ? 0 : s >= (int)ln.steps ? (int)ln.steps - 1 : s;
            m->ver++;
            redraw(view);
        } else {
            set_value(m, view, &ln, (uint32_t)m->sel, value_of(&ln, (uint32_t)m->sel) + d);
        }
        return 0;
    }
    int r = stock(view, msg);
    if (msg[0] == 0x66)
        eu_plain(view);
    view[V_PADPICK + W_HIDDEN] = 1;                    /* no Play Pad in MOD (stock shows it for every non-PADS mode) */
    hide(view + V_PAD_BTN, 1);                         /* ... nor its header button (stock's refresh shows it for KEYS) */
    hide(view + V_EVENT_BTN, 1);                       /* no Event page: its steppers are a note's pitch / velocity /
                                                          length / PLAY */
    if (view[V_EVENT]) {                               /* on from a Keys sequence: off, as stock's own Event button */
        fw_btn_on(view + V_EVENT_BTN, 0);
        fw_event_page(view, 0);
    }
    redraw(view);
    return r;
}

/* The piano roll's grid lines (bl @0x080bcb12, 0x080bcbb8, 0x080bcdf4 in its draw FUN_080bc974, through
   rollline_thunk.S): stock's line FUN_0808ea7e puts them one pixel call at a time (FUN_0808f524, about 7,400 calls and
   220,000 instructions a frame: the roll is drawn whole every frame, stock's view tick FUN_080c17e0 asks for it). A
   straight line on the 8-bit surface (+ 8 = 5) of the screen's orientation (+ 9 = 1) is written here as a span: the
   same pixels in the same order, each one where and only where stock's pixel call puts it (its coordinates cut to 16
   bits, y turned over and kept inside the height, x not checked). Any other line or surface: stock's own. */
typedef void (*line_fn)(const int32_t *p0, const int32_t *p1, int c, const uint8_t *sf);
#define fw_line      ((line_fn)FN(0x0808ea7e))

void roll_line_b2(const int32_t *p0, const int32_t *p1, int c, const uint8_t *sf)
{
    int32_t x0 = p0[0], y0 = p0[1], x1 = p1[0], y1 = p1[1];
    if (sf[8] != 5 || sf[9] != 1 || (x0 != x1 && y0 != y1)) {
        fw_line(p0, p1, c, sf);
        return;
    }
    uint8_t *buf = *(uint8_t *const *)sf;
    uint32_t w = *(const uint16_t *)(sf + 4), h = *(const uint16_t *)(sf + 6);
    uint8_t v = (uint8_t)c;
    if (x0 == x1) {                                   /* stock's first test: one x, y from the lower end up */
        int32_t lo = y0 < y1 ? y0 : y1, hi = y0 < y1 ? y1 : y0;
        uint8_t *col = buf + (uint16_t)x0;
        if (lo >= 0 && hi <= 0xffff) {                /* y as it is: the rows past the top are the ones stock skips */
            if (hi > (int32_t)h - 1)
                hi = (int32_t)h - 1;
            uint8_t *p = col + (h - 1 - (uint32_t)lo) * w;
            int32_t n = hi - lo + 1, w1 = -(int32_t)w, w2 = 2 * w1, w3 = 3 * w1;
            for (; n >= 4; n -= 4, p += 4 * w1) {     /* the same pixels from the lower end up, four a turn */
                *(volatile uint8_t *)p = v;
                *(volatile uint8_t *)(p + w1) = v;
                *(volatile uint8_t *)(p + w2) = v;
                *(volatile uint8_t *)(p + w3) = v;
            }
            for (; n > 0; n--, p += w1)
                *(volatile uint8_t *)p = v;
        } else {
            for (int32_t y = lo; y <= hi; y++) {
                uint32_t r = h - (uint16_t)y - 1;
                if (r < h)
                    *(volatile uint8_t *)(col + r * w) = v;
            }
        }
    } else {                                          /* one y (p0's), x from the lower end up */
        int32_t lo = x0 < x1 ? x0 : x1, hi = x0 < x1 ? x1 : x0;
        uint32_t r = h - (uint16_t)y0 - 1;
        if (r >= h)
            return;                                   /* stock's every pixel call returns */
        uint8_t *row = buf + r * w;
        if (lo >= 0 && hi <= 0xffff) {               /* x as it is: one run of bytes, a word at a time inside */
            uint8_t *p = row + lo, *end = row + hi + 1;
            uint32_t v4 = v * 0x01010101u;
            for (; p < end && ((uint32_t)p & 3); p++)
                *(volatile uint8_t *)p = v;
            for (; p + 4 <= end; p += 4)
                *(volatile uint32_t *)p = v4;
            for (; p < end; p++)
                *(volatile uint8_t *)p = v;
        } else {
            for (int32_t x = lo; x <= hi; x++)
                *(volatile uint8_t *)(row + (uint16_t)x) = v;
        }
    }
}

/* padcol_draw.c padcol_clut_b2: once a GUI frame, bank 2 live */
void stepmod_frame(uint8_t *gui)
{
    if ((uint32_t)gui >> 30 != 3u)
        return;                                       /* none, or not in SDRAM, where stock builds it: no view to read */
    uint8_t *view = gui + PIANO, *roll = view + V_ROLL;
    struct stepmod *m = SM_OF(view, view_vt);          /* the view's vtable ours (put in on the first frame, below) */
    if (m->view_vt[12] != (const void *)eu_notify && !(m = sm()))
        return;
    uint8_t *reg = REGISTRY;
    if (reg) {
        uint8_t *e = reg + STEPMOD_PARAM * 0x1cu;
        if (*(const uint16_t *)e == STEPMOD_PARAM && *(const uint32_t *)(e + REG_NAMES) == STOCK_NAMES) {
            *(const char *const **)(e + REG_NAMES) = mode_names;
            *(uint32_t *)(e + REG_COUNT) = 4;
        }
    }
    if (*(const uint32_t *)view == VIEW_VT) {         /* once, at the first frame: both views are built at boot */
        for (int i = 0; i < 32; i++)
            m->view_vt[i] = (const void *)((const uint32_t *)VIEW_VT)[i];
        m->view_vt[0] = (const void *)view_tick;        /* G4: the roll's own redraw requests */
        m->view_vt[12] = (const void *)eu_notify;      /* the mode list's five entries, EDIT's Circle On/Off */
        m->view_vt[13] = (const void *)view_msg;
        *(const void ***)view = m->view_vt;
        uint8_t *tab = gui + TAB_VIEW;
        int same = *(const uint32_t *)tab == TAB_VT;
        for (int i = 0; i < 16; i++)
            same &= i == 12 || (uint32_t)tab_vt[i] == ((const uint32_t *)TAB_VT)[i];
        if (same)
            *(const void *const **)tab = tab_vt;       /* the Seq tab's mode row (EUCLID) */
        if (*(const uint32_t *)roll == ROLL_VT) {      /* the roll is the view's member: the only store of ROLL_VT is
                                                          its constructor (FUN_080ba0f8, literal @0x080ba3f0), called
                                                          only from the view's (bl @0x080c04f2, FUN_080c04dc, which
                                                          stores VIEW_VT), itself called once (bl @0x0808bee0) */
            for (int i = 0; i < 16; i++)
                m->roll_vt[i] = (const void *)((const uint32_t *)ROLL_VT)[i];
            m->roll_vt[0] = (const void *)roll_tick;
            rt_slot(m);
            m->roll_vt[4] = (const void *)roll_down;
            m->roll_vt[5] = (const void *)roll_move;
            m->roll_vt[6] = (const void *)roll_up;
            *(const void ***)roll = m->roll_vt;
            m->last = -1;
        }
    }
    m->g4_prev = m->g4_cur;                            /* G4: what the roll showed after the last frame; 0 when it was */
    m->g4_cur = 0;                                     /* not ticked (another screen) or showed an overlay */
    if (EU_PEND(m))
        eu_frame();                                    /* a EUCLID flag waiting for its cell to read PADS */
    uint32_t eum = EU_MASK(m);
    if (eum | m->eu_knob) {                            /* a EUCLID sequence: its Step Count knobs stop at 64; the frame */
        m->eu_knob = eum != 0;                         /* after the last one left, the shown knob's top goes back */
        eu_knobs(gui, eum);
    }
    if (m->sync_id) {
        struct smq *q = smq(m);                        /* the engine gets the edits (a playing sequence plays on) */
        flush(m, q->posted < SMQ_FRAME ? SMQ_FRAME - q->posted : 0u);
        q->posted = 0;
    }
}
