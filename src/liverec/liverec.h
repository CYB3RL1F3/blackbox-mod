/*
 * LIVE REC ("LREC", 2.6): a modulation source that records what the hand does to a parameter and plays it back
 * exactly. 2.7: a take runs from one REC press to the next (or STOP) in real time and loops over exactly that span (a
 * "free" take, format 0x20); 2.6's takes of 1 or 2 whole loops (format 0x10) still load, play and save as in 2.6. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2 only:
 *   liverec_eng.c  the take engine: REC, capture, playback, the lanes' life (audio, GUI and disk sides), the sends
 *                  (fxsend.c)
 *   liverec_xml.c  a take in preset.xml: src="lv..." (savexml.c / the loader, through seqpage.c's two stubs)
 *   liverec_ui.c   the Source row "LIVE REC", the Take row, the knob's label and its played value (with seqpage.c, ccvis.c)
 * Without bank 2 an LREC slot does nothing, loads as "none" and the Source lists are bank 1's (no LIVE REC).
 * This is the one header the three files share. Rules for all three: no memset / memcpy (field by field), no 64-bit
 * division or modulo (no libgcc in bank 2), no call into bank 1's mod code, stock only at fixed addresses.
 */
#ifndef LIVEREC_H
#define LIVEREC_H
#include <stdint.h>
#include "core/j3.h"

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
#define LR_KEPT_LANES   32u                     /* lanes 16..47: no lane, a take that Pack keeps as text (liverec_xml.c) */
#define LR_IS_KEPT(c)   (LR_IS_SRC(c) && LR_LANE(c) - LR_LANES < LR_KEPT_LANES)
#define LR_CODE_NOLANE  LR_CODE(LR_NOLANE, 0)   /* 0x203f */
#define LR_CODE_PEND    LR_CODE(LR_NOLANE, 1)   /* 0x207f: a slot picked LIVE REC whose lane comes at the next REC press
                                                   (2.7): its lane is reserved (LR_SOFT) until then, its Amount as it was */
#define LR_CODE_PEND0   LR_CODE(LR_NOLANE, 2)   /* 0x20bf: the same, its Amount set from 0 to 100 % by the pick: another
                                                   Source picked before a take exists puts the 0 back (seqpage.c) */
#define LR_CODE_APPLY   LR_CODE(LR_NOLANE, 4)   /* 0x213f: never in a slot: a setup message the tick posts to itself
                                                   (liverec_eng.c lfo_tell, lr_slot_env) */
#define LR_IS_PEND(c)   ((uint32_t)(c) == LR_CODE_PEND || (uint32_t)(c) == LR_CODE_PEND0)

#define LR_ROW          7u                      /* LIVE REC's row in a pad page's Source list (param 0x53): right after
                                                   MOD SEQ (bank 1's index 6, duck.c); bank 1's rows 7..16 show one row
                                                   lower there (2.7, by request; liverec_ui.c, seqpage.c) */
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
/* 2.7: free takes (REC to REC, real time) longer than LR_CAP go on in chunks of the arena (struct lr_arena) */
#define LR_CHUNKS       48u                     /* chunks in the arena */
#define LR_CHUNK        512u                    /* events in a chunk */
#define LR_TAKE_MAX     (LR_CAP + LR_CHUNKS * LR_CHUNK)   /* 24,960 events: 66.5 s of a change in every block */
#define LR_SECS         17u                     /* lr_lane.bind of a free take: its clock is the audio block (engine's
                                                   sample clock >> 7), 375 a second, running only while playing */
#define LR_LOOPS_FREE   3u                      /* lr_lane.loops of a free take (2.6 takes: 1 or 2) */
#define LR_LOOPS_KNOB   4u                      /* ... of a free take of a knob setting (Pitch, Start, Length, Loop
                                                   Start / End: an int of the engine's pad, no entry of the sum; its
                                                   events hold that int; format 0x21): played by writing the int as
                                                   stock's own event does */
#define LR_IS_FREE(lp)  ((uint32_t)(lp) - LR_LOOPS_FREE < 2u)
#define LR_START_NOW    0xffffffffu             /* lr_lane.start of a loaded free take: it starts where it is first played */
#define LR_GRACE        48u                     /* blocks (128 ms) after a free take's commit or restart in which a hand
                                                   change takes the reference again instead of muting the take */

/* ---- owners: whose slot a lane is ---- */
#define LR_OWN_PAD(p)   (0x100u + (p))          /* pad p = row * 4 + col (0..15): its parameters and its FX 1-4 sends */
#define LR_OWN_FX(c)    (0x8000u | ((c) & 0x7fffu))     /* an FX cell (LR_FX_CELLS only) */
#define LR_OWN_MAC      0x300u                  /* 2.13, a macro (macro.h): the project's EQ record holds the slots of
                                                   the four, the target (mac_id) tells them apart */
#define LR_BAR          16u                     /* lr_lane.bind: the bar clock (no sequence was playing) */
#define LR_BAR_TICKS    3840u                   /* a bar: four beats of 960 ticks (preroll.c) */

/* ---- one event: the hand's value from `pos` on, until the next event (the last one until the take wraps) ---- */
struct lr_ev {
    uint32_t pos;                               /* ticks from the take's start: 0 .. loops * len - 1, non-decreasing;
                                                   event 0 is at 0 (the hand when the take started) */
    float h;                                    /* the hand. Pads: the knob's entry plus its CC slots, summed in
                                                   FUN_0806fb30's order, in the sum's own float units (Level with
                                                   Saturation on, where stock takes the knob out of it: the same units).
                                                   Sends: the gain stock mixes the send at */
};

/* ---- one lane, in the pool. + 0 / + 4 is a source object: the parameter sum reads amount x the float at + 4 ---- */
enum { LR_FREE, LR_LOADED, LR_BOUND, LR_SOFT };    /* lr_lane.bound (LR_SOFT, 2.7: reserved for a slot holding
                                                   LR_CODE_PEND*, in no mask but the engine's soft one; the REC press makes it
                                                   LR_BOUND in the block the take starts, the GUI then writes its code) */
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
    uint32_t len;                               /* + 20: the loop L in its clock's ticks, frozen when the take began (a
                                                   free take: its length T in blocks) */
    uint32_t start;                             /* + 24: where the take begins, mod loops * len, in the same ticks (a free
                                                   take: its anchor mod T; LR_START_NOW: where it is first played) */
    uint16_t buf;                               /* + 28: the buffer that holds it (pool ev[buf], then the arena's chunks
                                                   list[buf][] past LR_CAP events) */
    uint16_t count;                             /* its events (0 with LR_EMPTY; up to LR_TAKE_MAX) */
    uint32_t serial;                            /* + 32: + 1 at every commit / clear / load of the take */
    uint8_t req;                                /* + 36: LR_R_* */
    uint8_t mbind;                              /* + 37: a free take's sequence (0..15, LR_BAR, 0xff none) at its start */
    uint16_t mfrac;                             /* + 38: ... and where in its loop the take began, x 65536 (the data a
                                                   start aligned to the sequence would need: lr_state sync) */
    uint8_t eng[88];                            /* + 40: the engine's own */
};
_Static_assert(sizeof(struct lr_lane) == 128, "struct lr_lane: 128 bytes");

/* ---- the pool: taken once, lazily (lr_pool(1)), from the permanent allocator; never freed ---- */
#define LR_POOL_MAGIC   0x4c525031u             /* "1PRL" */
struct lr_pool {
    uint32_t magic;
    uint32_t bytes;                             /* sizeof(struct lr_pool) */
    uint32_t _r[6];                             /* the GUI's [0..3] (liverec_eng.c lr_frame); [4] the arena (2.7, 0
                                                   until taken); [5] bit 0: no room for the arena, bit 1: being taken */
    struct lr_lane lane[LR_LANES];
    struct lr_ev ev[LR_BUFS][LR_CAP];           /* the buffers: one per lane always, LR_SPARE for captures */
    char xbuf[LR_XBUF];                         /* the encode buffer (liverec_xml.c, disk task) */
};
_Static_assert(sizeof(struct lr_pool) % 32u == 0, "the pool keeps later permanent allocations on 32 bytes");

/* ---- the arena (2.7): taken from the permanent allocator when the first take starts (the GUI or the disk task:
   the audio task never allocates, FUN_0804436c has no lock), never freed. A buffer's events past LR_CAP are in the
   chunks list[buf][0..], in order. Chunks are taken by the audio task (capture), the disk task (a loaded take) and the
   GUI task (a pasted copy) with an atomic compare and swap on `free`; the audio task lets go of a take's chunks (commit,
   Clear, a freed lane, a load) into `defer` while a reader holds a pin (the save, a pasted copy: reading pinb[r]),
   into `free` otherwise; the last pin to go frees `defer` (pin and unpin in a critical section) ---- */
#define LR_ARENA_MAGIC  0x4c524132u             /* "2ARL" */
#define LR_ARENA_HEAD   1024u
struct lr_arena {
    uint32_t magic;
    uint32_t bytes;
    uint32_t free[2];                           /* bit c: chunk c is free */
    uint32_t defer[2];                          /* chunks let go while pinned */
    uint8_t pin;                                /* bit r: reader r (0 the save, 1 a paste's copy) reads buffer pinb[r] */
    uint8_t pinb[2];
    uint8_t _r0;
    uint32_t _r[2];
    uint8_t list[LR_BUFS][LR_CHUNKS];
    uint8_t _pad[LR_ARENA_HEAD - 36u - LR_BUFS * LR_CHUNKS];
    struct lr_ev ch[LR_CHUNKS][LR_CHUNK];
};
_Static_assert(__builtin_offsetof(struct lr_arena, ch) == LR_ARENA_HEAD && sizeof(struct lr_arena) % 32u == 0,
               "the arena: a 1 KB head, then the chunks; later permanent allocations stay on 32 bytes");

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
    uint8_t ui[128];                            /* the screens' own: liverec_ui.c's, then from LR_UI_ROWS scr_ui.h's */
#define LR_UI_ROWS 72u
    uint8_t xml[16];                            /* liverec_xml.c's own */
};
_Static_assert(sizeof(struct lr_state) <= J3_LREC_BYTES, "j3.h gives LIVE REC J3_LREC_BYTES");

/* what the Take row and the knob label show (lr_ui_state); LR_UI_SECS: a free take, its length in seconds */
enum { LR_UI_EMPTY, LR_UI_ARMED, LR_UI_REC, LR_UI_LOOP1, LR_UI_LOOP2, LR_UI_NOLANE, LR_UI_SECS };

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
void lr_slot_env(const uint8_t *engine, const uint8_t *cmd);   /* a slot message, ENV / LFO 2 / LFO 3, before any pad has it
                                                   (seqsrc.c): envmod.c sets these up on a Clip / Slicer pad itself */
void lr_setup_end(void);                        /* after the whole pad slot setup (seqsrc.c): a take it took off its
                                                   parameter plays again in the same block */
/* GUI task */
void lr_frame(void);                            /* wt_poll_b2, first, once a frame once a pool exists (no pool: it
                                                   would return at once): lanes claimed after a load, a pasted pad's
                                                   copies given lanes of their own (one cell a frame), orphans handed
                                                   to a copy or freed, CC masks */
uint32_t lr_pick(uint32_t owner, unsigned target, unsigned slot);   /* a slot given a lane now (2.6's pick; the copies,
                                                   the tests): the code to write (a fresh empty lane, bound to the slot);
                                                   LR_CODE_NOLANE without room or during a load */
int lr_soft(uint32_t owner, unsigned target, unsigned slot, int a0);   /* 2.7: a slot now holds LR_CODE_PEND*: its lane
                                                   reserved (LR_SOFT; the pool at the first), the REC press binds it in the
                                                   block the take starts. 1 = reserved (or already), 0 = no lane (no room, a
                                                   load, another slot's take on the destination) */
void lr_unsoft(uint32_t owner, unsigned target, unsigned slot);   /* 2.7: the slot no longer holds LR_CODE_PEND*: its
                                                   reservation goes (a lane the press already bound goes as an orphan) */
int lr_soft_lane(uint32_t owner, unsigned target, unsigned slot);   /* the lane reserved or bound for a slot holding
                                                   LR_CODE_PEND* (fxsend.c's send mixes), -1 none */
int lr_restore0(uint32_t code);                 /* 2.7: 1 = a slot holding code had its Amount set from 0 by its LIVE REC
                                                   pick and no take was recorded on it since (another Source puts 0 back) */
void lr_clear(uint32_t code);                   /* "Clear": the take empties from the next block */
unsigned lr_ui_state(uint32_t code, uint32_t owner, unsigned target, unsigned slot);   /* LR_UI_* of the slot (owner,
                                                   target, slot) holding code: LR_UI_NOLANE if its lane is another
                                                   slot's (a pasted pad's copy of the code before it gets its own) or a
                                                   LR_CODE_PEND* slot has none reserved; LR_UI_SECS: lr_ui_secs gives the
                                                   take's length */
/* 2.13, a macro's slot (owner LR_OWN_MAC): where the take of the lane `code` names has its value, 0 .. 1, right for the
   block once lr_tick ran, and in *ui its LR_U_* byte: the value counts while LR_U_PLAYING is up, else the hand does.
   0: no lane (LR_CODE_PEND*, "No lane"). Both stay readable for good (the pool is never freed): asked for again when the
   slot's code changes */
const float *lr_lane_value(uint32_t code, const volatile uint8_t **ui);
unsigned mac_rec_mark(unsigned macro);          /* the take of MAC1 .. MAC4 (0 .. 3): LR_UI_ARMED, LR_UI_REC, else 0 */
uint32_t lr_ui_secs(void);                      /* the length (blocks) of the free take the last LR_UI_SECS answer was for */
/* disk task */
void lr_fileop(const uint8_t *mgr);             /* file_cmd_b2, first, every pass: a project load next -> LR_L_REQ; the
                                                   load over -> LR_L_IDLE, loads + 1 */
int lr_unload(void);                            /* ... the lanes a .clipgrp's takes got, before a project load. 1: next pass */
int lr_lane_load(void);                         /* the decoder: a fresh LR_LOADED lane (gen + 1, LR_EMPTY, its own buffer)
                                                   or -1; during a load it first waits (at most ~10 ms) for LR_L_ACK */
/* any task but the audio one: the arena, 0 if none; create: take it now if free SDRAM >= its size + LR_MARGIN */
struct lr_arena *lr_arena(int create);
int lr_chunk_take(struct lr_arena *a);          /* a free chunk (atomic), -1 none */
void lr_chunks_free(struct lr_arena *a, unsigned buf, unsigned n);   /* buffer buf's chunks for n events back to free
                                                   (chunks nobody else has seen: the decoder's, a copy's) */
void lr_pin(struct lr_arena *a, unsigned r, unsigned buf);   /* reader r reads buffer buf (its short part and chunks) */
void lr_unpin(struct lr_arena *a, unsigned r);

/* ---- liverec_xml.c (disk task) ---- */
const char *lr_xml_name(uint32_t code);         /* sx_src_name_b2 for an LREC code: "lv" + the committed take */
uint32_t lr_xml_code(const char *name);         /* sx_src_code_b2 for a name starting "lv": its code */
void lr_xml_pass(struct lr_state *st);          /* each pass: a Pack that is over gives back the takes it has kept */

/* ---- liverec_ui.c (GUI task) ---- */
void lrui_frame(void);                          /* nothing to do: the work runs from sqp_frame (lrui_marks); not called */
void lrui_padview_draw(uint8_t *view, const uint8_t *dc);   /* padview_draw_b2, after the header's wave */

/* ---- shared helpers ---- */
static inline struct lr_ev *lr_buf(struct lr_pool *p, unsigned buf)
{
    return p->ev[buf < LR_BUFS ? buf : 0];
}
static inline struct lr_arena *lr_arena_of(const struct lr_pool *p)
{
    struct lr_arena *a = (struct lr_arena *)p->_r[4];
    return a && a->magic == LR_ARENA_MAGIC ? a : 0;
}
/* event i of buffer buf (i < LR_CAP: the pool's buffer; past it the arena's chunks, which a must have) */
static inline struct lr_ev *lr_ev_at(struct lr_pool *p, struct lr_arena *a, unsigned buf, unsigned i)
{
    if (i < LR_CAP)
        return &p->ev[buf][i];
    i -= LR_CAP;
    return &a->ch[a->list[buf][i >> 9] % LR_CHUNKS][i & (LR_CHUNK - 1u)];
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
