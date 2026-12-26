/*
 * LIVE REC ("LREC", 2.6): a modulation source that records what the hand does to a parameter over 1 or 2 whole loops
 * and plays it back exactly. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2 only:
 *   liverec_eng.c  the take engine: REC, capture, playback, the lanes' life (audio, GUI and disk sides), the sends
 *                  (fxsend.c)
 *   liverec_xml.c  a take in preset.xml: src="lv..." (savexml.c / the loader, through seqpage.c's two stubs)
 *   liverec_ui.c   the Source row "LREC", the Take row, the knob's label and its played value (with seqpage.c, ccvis.c)
 * Without bank 2 an LREC slot does nothing, loads as "none" and the Source lists are stock's.
 * This is the one header the three files share. Rules for all three: no memset / memcpy (field by field), no 64-bit
 * division or modulo (no libgcc in bank 2), no call into bank 1's mod code, stock only at fixed addresses.
 */
#ifndef LIVEREC_H
#define LIVEREC_H
#include <stdint.h>
#include "j3.h"

/* ---- the source code: what a mod slot's 16-bit src holds for LREC ----
   0x2000 | gen << 6 | lane: below SEQ's 0x4000 (so STEPMOD_IS_SRC and bank 1's NORMALISE patches never take it for
   SEQ), in no stock table (stock's codes are 0..0x1d, 0x4000 SEQ, 0x8000 | ch << 7 | cc for MIDI CC) */
#define LR_SRC          0x2000u
#define LR_SRC_MASK     0xe000u
#define LR_IS_SRC(c)    (((uint32_t)(c) & LR_SRC_MASK) == LR_SRC)
#define LR_LANE(c)      ((uint32_t)(c) & 0x3fu)
#define LR_GEN(c)       (((uint32_t)(c) >> 6) & 0x7fu)
#define LR_CODE(l, g)   (LR_SRC | (((uint32_t)(g) & 0x7fu) << 6) | ((uint32_t)(l) & 0x3fu))
#define LR_NOLANE       0x3fu                   /* lane 63: an LREC slot that got no lane (no room); plays nothing */
#define LR_CODE_NOLANE  LR_CODE(LR_NOLANE, 0)   /* 0x203f */

#define LR_ROW          17u                     /* LREC's index in the pad Source list (param 0x53): after SEQ (16) */
#define LR_FX_CELLS     0                       /* 1: also the delay / reverb list (param 0x54, index 7), once the engine
                                                   proves exact replay there (lr_setup_fx); 0: that list stays stock's 7 */

/* ---- sizes ---- */
#define LR_LANES        16u                     /* lanes 0..15 (the code has room for 63) */
#define LR_CAP          384u                    /* events in one buffer (the engine may raise it to 512: report) */
#define LR_SPARE        4u                      /* buffers beyond one per lane: lanes re-recorded in the same take */
#define LR_BUFS         (LR_LANES + LR_SPARE)
#define LR_XBUF         4096u                   /* the shared encode buffer (disk task only) */
#define LR_RAW_MAX      3000u                   /* a take's bytes before base64 (header and sum included): its src fits
                                                   LR_XBUF with "lv", the separators and the 0 */
#define LR_RAW_HEAD     19u                     /* the most the header and the sum take (2 + 3 varints of 5 + 2) */
#define LR_SEP_EVERY    448u                    /* base64 characters between two "'" separators: every run PrintString
                                                   hands Print stays under 0x200 (no heap in the save) */
#define LR_MARGIN       0x10000u                /* SDRAM left free after the pool is taken (wt_voice.c's HEAP_MARGIN) */

/* ---- owners: whose slot a lane is ---- */
#define LR_OWN_PAD(p)   (0x100u + (p))          /* pad p = row * 4 + col (0..15): its parameters and its FX 1-4 sends */
#define LR_OWN_FX(c)    (0x8000u | ((c) & 0x7fffu))     /* an FX cell (LR_FX_CELLS only) */
#define LR_BAR          16u                     /* lr_lane.bind: the bar clock (no sequence was playing) */
#define LR_BAR_TICKS    3840u                   /* a bar: four beats of 960 ticks (preroll.c) */

/* ---- one event: the hand's value from `pos` on, until the next event (the last one until the take wraps) ---- */
struct lr_ev {
    uint32_t pos;                               /* ticks from the take's start: 0 .. loops * len - 1, non-decreasing;
                                                   event 0 is at 0 (the hand when the take started) */
    float h;                                    /* the hand. Pads: the knob's entry plus its CC slots, summed in
                                                   FUN_0806fb30's order, in the sum's own float units. Sends: the gain
                                                   stock mixes the send at */
};

/* ---- one lane, in the pool. + 0 / + 4 is a source object: the parameter sum reads amount x the float at + 4 ---- */
enum { LR_FREE, LR_LOADED, LR_BOUND };          /* lr_lane.bound */
enum { LR_EMPTY, LR_TAKE };                     /* lr_lane.take */
#define LR_U_PLAYING    0x01u                   /* lr_lane.ui (audio): the take plays now */
#define LR_U_MUTED      0x02u                   /* ... a manual change holds it off until the next loop start */
#define LR_U_TOUCHED    0x04u                   /* ... the hand moved in this take: it is being recorded */
#define LR_U_FULL       0x08u                   /* ... its capture stopped (LR_CAP or LR_RAW_MAX): kept to there */
#define LR_R_CLEAR      0x01u                   /* lr_lane.req (GUI sets, audio clears): empty the take */
#define LR_LANE_TAG     0x4c520000u             /* lr_lane.tag: "RL" | lane */

struct lr_lane {
    uint32_t tag;                               /* + 0 */
    float value;                                /* + 4: audio only: what the slot adds (0 = nothing) */
    /* identity: the GUI task (lr_pick, the claim after a load, clones, frees); the disk task sets LR_LOADED */
    uint8_t gen;                                /* + 8: the code's generation; + 1 at every free */
    uint8_t bound;                              /* LR_FREE / LR_LOADED / LR_BOUND */
    uint8_t slot;                               /* 0..2 */
    uint8_t ccmask;                             /* bit s: slot s on the same destination is MIDI CC (part of the hand) */
    uint16_t owner;                             /* + 12: LR_OWN_* */
    uint16_t target;                            /* the destination's param id, as the slot record's dest */
    /* the committed take: the audio task (commit, clear) or the disk task (load, into an LR_LOADED lane); serial last */
    uint8_t take;                               /* + 16: LR_EMPTY / LR_TAKE */
    uint8_t loops;                              /* 1 or 2 */
    uint8_t bind;                               /* its clock: 0..15 the sequence in cell row * 4 + col, LR_BAR */
    uint8_t ui;                                 /* audio: LR_U_* */
    uint32_t len;                               /* + 20: the loop L in its clock's ticks, frozen when the take began */
    uint32_t start;                             /* + 24: where the take begins, mod loops * len, in the same ticks */
    uint16_t buf;                               /* + 28: the buffer that holds it (pool ev[buf]) */
    uint16_t count;                             /* its events (0 with LR_EMPTY) */
    uint32_t serial;                            /* + 32: + 1 at every commit / clear / load of the take */
    uint8_t req;                                /* + 36: LR_R_* */
    uint8_t _r[3];
    uint8_t eng[88];                            /* + 40: the engine's own */
};
_Static_assert(sizeof(struct lr_lane) == 128, "struct lr_lane: 128 bytes");

/* ---- the pool: taken once, lazily (lr_pool(1)), from the permanent allocator; never freed ---- */
#define LR_POOL_MAGIC   0x4c525031u             /* "1PRL" */
struct lr_pool {
    uint32_t magic;
    uint32_t bytes;                             /* sizeof(struct lr_pool) */
    uint32_t _r[6];
    struct lr_lane lane[LR_LANES];
    struct lr_ev ev[LR_BUFS][LR_CAP];           /* the buffers: one per lane always, LR_SPARE for captures */
    char xbuf[LR_XBUF];                         /* the encode buffer (liverec_xml.c, disk task) */
};
_Static_assert(sizeof(struct lr_pool) % 32u == 0, "the pool keeps later permanent allocations on 32 bytes");

/* ---- J3 + J3_LREC (zeroed at boot) ---- */
enum { LR_P_IDLE, LR_P_ARMED, LR_P_REC, LR_P_ENDING };     /* lr_state.phase (audio) */
enum { LR_L_IDLE, LR_L_REQ, LR_L_ACK };                     /* lr_state.load */
struct lr_state {
    struct lr_pool *pool;                       /* 0 until the first LREC use */
    uint32_t used;                              /* bit k: lane k is not LR_FREE (atomic or / and); 0 = the tick's early
                                                   out */
    uint8_t phase;                              /* audio: LR_P_* */
    uint8_t load;                               /* LR_L_REQ: a project load is next (disk); LR_L_ACK: the audio task
                                                   cancelled any take and freed every lane; LR_L_IDLE: no load */
    uint8_t pass;                               /* audio: the take's pass (0, 1) while recording */
    uint8_t bind;                               /* audio: the take's clock while armed / recording (0xff: none yet) */
    uint32_t serial;                            /* audio: + 1 at every phase change and commit (the screens) */
    uint32_t loads;                             /* disk: + 1 when a project load has ended (GUI: claim LR_LOADED lanes) */
    uint16_t progress;                          /* audio: where the take window is, 0..65535 over 2 loops */
    uint8_t resume;                             /* audio: a slot setup took a playing take off its parameter for
                                                   stock's setup of another slot (lr_setup_end puts it back) */
    uint8_t _r;
    uint8_t eng[40];                            /* the engine's own */
    uint8_t ui[128];                            /* the screens' own (e.g. the 18-name Source table) */
    uint8_t xml[16];                            /* liverec_xml.c's own */
};
_Static_assert(sizeof(struct lr_state) <= J3_LREC_BYTES, "j3.h gives LIVE REC J3_LREC_BYTES");

/* what the Take row and the knob label show (lr_ui_state) */
enum { LR_UI_EMPTY, LR_UI_ARMED, LR_UI_REC, LR_UI_LOOP1, LR_UI_LOOP2, LR_UI_NOLANE };

/* ---- liverec_eng.c ---- */
/* any task */
struct lr_state *lr_state(void);                /* J3 + J3_LREC; 0 without the J3 block */
struct lr_pool *lr_pool(int create);            /* the pool, 0 if none; create (GUI or disk task only): take it now if
                                                   free SDRAM >= its size + LR_MARGIN (checked in the critical section) */
struct lr_lane *lr_lane_of(uint32_t code);      /* the lane an LREC code names: 0 if no pool, LR_NOLANE, lane >=
                                                   LR_LANES, LR_FREE or another generation */
/* audio task */
void lr_tick(const uint8_t *engine, uint8_t *j3);   /* seqsrc_tick, every block: REC, takes, capture, playback */
int lr_setup_pad(uint8_t *pad, uint8_t *cmd, int class_b);   /* the pad slot setups, first: 1 = an LREC code, set up
                                                   here; 0 = any other code (its slot's lane, if any, is let go) */
int lr_setup_fx(uint8_t *engine, uint8_t *cmd); /* the delay / reverb slot setup: the same */
void lr_setup_end(void);                        /* after the whole pad slot setup (seqsrc.c): a take it took off its
                                                   parameter plays again in the same block */
/* GUI task */
void lr_frame(void);                            /* wt_poll_b2, first, once a frame once a pool exists (no pool: it
                                                   would return at once): lanes claimed after a load, a pasted pad's
                                                   copies given lanes of their own (one cell a frame), orphans handed
                                                   to a copy or freed, CC masks */
uint32_t lr_pick(uint32_t owner, unsigned target, unsigned slot);   /* a slot picked LREC: the code to write (a fresh
                                                   empty lane, bound to the slot); LR_CODE_NOLANE without room or
                                                   during a load */
void lr_clear(uint32_t code);                   /* "Clear": the take empties from the next block */
unsigned lr_ui_state(uint32_t code, uint32_t owner, unsigned target, unsigned slot);   /* LR_UI_* of the slot (owner,
                                                   target, slot) holding code: LR_UI_NOLANE if its lane is another
                                                   slot's (a pasted pad's copy of the code before it gets its own) */
/* disk task */
void lr_fileop(const uint8_t *mgr);             /* file_cmd_b2, first, every pass: a project load next -> LR_L_REQ; the
                                                   load over -> LR_L_IDLE, loads + 1 */
int lr_lane_load(void);                         /* the decoder: a fresh LR_LOADED lane (gen + 1, LR_EMPTY, its own buffer)
                                                   or -1; during a load it first waits (at most ~10 ms) for LR_L_ACK */

/* ---- liverec_xml.c (disk task) ---- */
const char *lr_xml_name(uint32_t code);         /* sx_src_name_b2 for an LREC code: "lv" + the committed take */
uint32_t lr_xml_code(const char *name);         /* sx_src_code_b2 for a name starting "lv": its code */

/* ---- liverec_ui.c (GUI task) ---- */
void lrui_frame(void);                          /* nothing to do: the work runs from sqp_frame (lrui_marks); not called */
void lrui_padview_draw(uint8_t *view, const uint8_t *dc);   /* padview_draw_b2, after the header's wave */

/* ---- shared helpers ---- */
static inline struct lr_ev *lr_buf(struct lr_pool *p, unsigned buf)
{
    return p->ev[buf < LR_BUFS ? buf : 0];
}
static inline unsigned lr_vlen(uint32_t v)      /* LEB128 bytes of v (1..5) */
{
    unsigned n = 1;
    while (v >= 0x80u) {
        v >>= 7;
        n++;
    }
    return n;
}
static inline uint32_t lr_zz(int32_t d)         /* zigzag: small differences either side -> small varints */
{
    return ((uint32_t)d << 1) ^ (uint32_t)(d >> 31);
}
static inline int32_t lr_unzz(uint32_t z)
{
    return (int32_t)(z >> 1) ^ -(int32_t)(z & 1u);
}
static inline uint32_t lr_fbits(float f)
{
    union { float f; uint32_t u; } v;
    v.f = f;
    return v.u;
}
static inline float lr_bitsf(uint32_t u)
{
    union { float f; uint32_t u; } v;
    v.u = u;
    return v.f;
}
/* the bytes event i adds to a take's encoding (the engine counts them while it captures: a take that would pass
   LR_RAW_MAX stops there, so every committed take encodes into LR_XBUF) */
static inline unsigned lr_ev_bytes(const struct lr_ev *prev, const struct lr_ev *e)
{
    uint32_t pp = prev ? prev->pos : 0u, pb = prev ? lr_fbits(prev->h) : 0u;
    return lr_vlen(e->pos - pp) + lr_vlen(lr_zz((int32_t)(lr_fbits(e->h) - pb)));
}

#endif
