/*
 * Sequencer: a note added or moved just ahead of the playhead plays on this pass. Original 1010music Blackbox, 3.1.9.
 *
 * Stock: a pattern keeps its notes sorted by start in a list whose [2] is the play index (the next note to play; the
 * player plays notes while start + loop start < now and advances it). A sorted insert (FUN_08063938) bumps the index
 * when the new note lands at or before it, so a note dropped right ahead of the playhead lands exactly at the index
 * and is counted as already played; so is one added after the last note. It sounds only on the next pass.
 *
 * This wraps the note-seq object's edit methods (vtable 0x080d0744: +0x58 add / update, +0x5c delete). After the
 * stock edit, if the edited pattern is the one playing, the index is recomputed from where the playhead really is:
 * index = number of notes with start < now - loop start; the note just placed also plays if it landed at most
 * GRACE ticks behind the playhead with nothing in between. Notes ahead of the playhead play on time this pass; notes
 * behind it, or already under it, wait for the next pass; nothing is skipped or played twice.
 * "now" is recorded per sequence by wrapping the call to the player (it is computed exactly as the player does, so
 * it is there even while the pattern is empty). Time-stretched sequences (+0x5e) are left stock.
 * The note stock's REC records (FUN_0805c810 records into the sequence only while +0x51, the engine's record target,
 * param 0x6e, is set) keeps stock's index. It reaches this method at its release (the app's FUN_080a02c0 sends it with
 * its length, @0x080a074c), stamped at its press: the fix would play it again there (behind the playhead within GRACE,
 * or quantised ahead of it), a second hit after the live one. Stock's sorted insert counts it as played, so it sounds
 * from the next pass, as on stock. Only that note: every other add or move (EUCLID, the roll, UNDO, paste) gets the
 * fix while REC records too. The post's word +0x20 (the method's third argument) tells them apart: the recorder's
 * call passes the cell's id there (no stock caller does), so only its note arrives with the sequence's own id; the
 * post FUN_0804c798 stays stock's for every caller. A delete while it records keeps stock's list rules: they keep a consistent index
 * as they are, and re-counting it from "now" would put a note recorded quantised ahead back ahead of the playhead.
 *
 * MOD sequences (mode 3, stepmod.h; CYBERBOX, bank 2 live): the player is never called for one. seq_play hands bank 2
 * (stepmod.h stepmod_play, through ratchet_play.c) its "now" and the engine's sequence object for the SEQ source and returns before the player,
 * so no voice, MIDI note, pad light, choke, ducker or envelope ever starts from its steps; loop wrap and pattern
 * change stay the caller's. Which cells are MOD: sm_mode, on the one read of the mode in FUN_080985a0, the send of a
 * cell's settings to the engine that every change goes through (switch, load, copy, paste, UNDO, New). The engine
 * itself is told PADS for MOD (0xb8 = mode == 1), so nothing on its side takes the steps as Keys notes either.
 * Bank 2 erased (no mask): seq_play reads the cell's mode itself and skips the player for a MOD sequence just the same.
 */
#include <stdint.h>


typedef int64_t *(*clock_fn)(int64_t *out, const void *clock, uint32_t lo, int32_t hi);

/* stock's, called with a plain bl (seqmode_thunk.S): 4 bytes a call instead of a literal and a blx */
void sf_list_set(void *list, void *event);
void sf_list_del(void *list, uint32_t id);
void sf_player(uint8_t *seq, const void *clock, int32_t a, int32_t b, uint32_t e);
#define fw_list_set sf_list_set
#define fw_list_del sf_list_del
int64_t *groove_s2t(int64_t *out, uint8_t *clock, uint32_t lo, int32_t hi);   /* groove.c */
#define fw_clock(out, clk, lo, hi) groove_s2t((out), (uint8_t *)(clk), (lo), (hi))   /* clock position -> sequencer time, through the Groove (3.3.q) */
#define fw_player   sf_player                            /* plays the notes due in this block (0x0805d1d8) */
uint32_t live_fw_setting(const void *store, unsigned id);   /* live_thunk.S: stock's FUN_08093e9c (0 when absent) */
#define fw_cell_param live_fw_setting

#define SEQ_PATTERNS  0x320      /* pattern states, 0x48 bytes each */
#define PATTERN_SIZE  0x48
#define PATTERNS      0x20
#define SEQ_PLAYING   0xc20      /* -> the playing pattern state */
#define SEQ_STRETCH   0x5e       /* time-stretched playback: event times are scaled; left alone */
#define SEQ_REC       0x51       /* stock's REC records into this sequence (param 0x6e) */
#define PAT_LIST      0x0c       /* event list: [0] u16 *handles (sorted), [1] count, [2] play index, [4] -> pool */
#define PAT_BASE      0x38       /* int64: this pass's loop start, same units as event starts */
#define EVENT_SIZE    0x18
#define EVENT_START   0x04
#define EVENT_ID      0x0c
#define GRACE         240        /* ticks (960 per 16th = a 64th): a note placed this close behind the playhead
                                    still plays, a hair late; the report: notes "close" ahead did not sound */

void bkp_enable(void);
int b2_live(void);                                         /* cpu.c */
void sm_mode_b2(const uint8_t *store, uint32_t mode);      /* stepmod.c (bank 2) */
int rt_play_b2(uint8_t *seq, const int64_t *now);          /* ratchet_play.c (bank 2): 1 = handled there (MOD: stepmod.h
                                                             stepmod_play, recorded, not played; ratchets: played there) */

/* bl @0x08098610 (FUN_080985a0 reads the cell's mode to send 0xb8 = KEYS to the engine): the same read, and the cell's
   bit in the MOD mask follows it (bank 2). store = one of the cell's pattern stores. */
uint32_t sm_mode(const uint8_t *store, unsigned param)
{
    uint32_t mode = fw_cell_param(store, param);
    if (b2_live())
        sm_mode_b2(store, mode);
    return mode;
}

/* "now" per sequence, in backup SRAM. 2.5: a sequence's slot is its cell (the engine's id 0x10000 | row << 8 | col:
   row << 2 | col), not the first free one of 32 found by a scan on every call. The engine has one more note-seq object,
   id 0x20303: it, or any other id, gets the 17th slot. A slot that holds another object (a sequence of an earlier
   project, the other id, or the slot as backup SRAM kept it) is never read for this one: this one takes it over when it
   plays, and until then an edit of it is left stock, as when nothing was recorded. */
#define SLOTS 17
struct seq_clock {
    uint32_t magic;
    struct {
        const void *seq;
        int64_t now;
    } slot[SLOTS];
};
#define CLK ((volatile struct seq_clock *)0x38800700u)   /* backup SRAM, after comp.c's state */
#define MAGIC 0x53514332u        /* "SQC2" (2.5: indexed by cell, 17 slots; "SQC1" scanned 32) */
_Static_assert(0x38800700u + sizeof(struct seq_clock) <= 0x38800818u, "the clock slots run into groove.c's MEMO");

#define SEQ_ID    0x18                                     /* the engine's id: 0x10000 | row << 8 | col */
static unsigned cell(const uint8_t *seq)
{
    uint32_t id = *(const uint32_t *)(seq + SEQ_ID);
    return (id >> 6 | id) & 15u;                           /* row << 2 | col */
}

/* The sequence's slot (backup SRAM switched on, the table set up if it is not ours yet); slot.seq says whether it
   holds this sequence's "now" */
static unsigned slot_of(const void *seq)
{
    bkp_enable();
    if (CLK->magic != MAGIC) {
        for (int i = 0; i < SLOTS; i++)
            CLK->slot[i].seq = 0;
        CLK->magic = MAGIC;
    }
    uint32_t id = *(const uint32_t *)((const uint8_t *)seq + SEQ_ID);
    return (id & ~0x303u) == 0x10000u ? cell(seq) : SLOTS - 1;
}

/* Without bank 2 (no mask, no source): a MOD sequence still never reaches the player, so its values (where a Keys note
   has its pitch) never play as notes. The mode from the cell's own store (layer 0, where 0xb7 lives), read only here,
   with bank 2 erased. Any id lands on one of the 16 cells (k + k / 4 <= 15), so the read is always a real store. */
#define APP_CELLS (0x24020088u + 0x1c00u)                 /* the app's sequence cells: row x 0x370 + col x 0xb0 */
static int seq_mod(const uint8_t *seq)
{
    unsigned k = cell(seq);
    return fw_cell_param((const uint8_t *)APP_CELLS + (k + (k >> 2)) * 0xb0u, 0xb7) == 3;   /* (row x 5 + col) x 0xb0 */
}

/*
 * Replaces the one call to the player (bl @0x0805d9a4). The player's first act is now = FUN_08069c94(clock,
 * clock[0..1] + a + b), then it plays every note with start + loop start < now; record that same now.
 */
void seq_play(uint8_t *seq, const void *clock, int32_t a, int32_t b, uint32_t e)
{
    int64_t t = *(const int64_t *)clock + (int64_t)a + (int64_t)b, now;   /* groove_s2t writes it on every path */
    fw_clock(&now, clock, (uint32_t)t, (int32_t)(t >> 32));
    unsigned i = slot_of(seq);
    CLK->slot[i].seq = seq;
    CLK->slot[i].now = now;
    if (b2_live() ? rt_play_b2(seq, &now) : seq_mod(seq))
        return;                                           /* MOD: silent, nothing of the player runs; or bank 2 played it */
    fw_player(seq, clock, a, b, e);
}

static void fix_index(uint8_t *seq, unsigned idx, uint32_t edited_id)
{
    uint8_t *pattern = seq + SEQ_PATTERNS + idx * PATTERN_SIZE;
    if (*(uint8_t **)(seq + SEQ_PLAYING) != pattern || seq[SEQ_STRETCH])
        return;
    unsigned i = slot_of(seq);
    if (CLK->slot[i].seq != seq)
        return;                                           /* no "now" recorded for this one */
    int64_t rel = CLK->slot[i].now - *(int64_t *)(pattern + PAT_BASE);
    uint32_t *list = (uint32_t *)(pattern + PAT_LIST);
    const uint16_t *handles = (const uint16_t *)list[0];
    uint32_t count = list[1];
    const uint8_t *pool = *(const uint8_t **)list[4];
    uint32_t k = 0;
    while (k < count && (int64_t)*(const uint32_t *)(pool + (handles[k] & 0x3fff) * EVENT_SIZE + EVENT_START) < rel)
        k++;
    /* The note just placed, if it landed a hair behind the playhead and nothing else sits between it and the
       playhead: play it now (slightly late) instead of a whole pass later. */
    if (edited_id && k > 0) {
        const uint8_t *ev = pool + (handles[k - 1] & 0x3fff) * EVENT_SIZE;
        if (*(const uint32_t *)(ev + EVENT_ID) == edited_id && (int64_t)*(const uint32_t *)(ev + EVENT_START) >= rel - GRACE)
            k--;
    }
    list[2] = k;
}

/* Note-seq vtable +0x58 (stock 0x0805c0d8, which ignores its third argument): add or update a note in pattern idx.
   tag = the word the engine's add / update post FUN_0804c798 carried at +0x20 (its r3; r1, the cell's id, routes the
   post to this sequence, whose id is at +0x18). Stock posts 0, the app word +0x8cbc, or a new event's id there; the
   recorder's send (FUN_080a02c0 @0x080a074c, reordered in place by patches/seqfix.py, same 3 instructions) posts the
   cell's id, so the recorded note is the add whose word is this sequence's own id. The post itself is stock's for
   every caller: nothing is added to it. */
void seq_set(uint8_t *seq, void *event, uint32_t tag, unsigned idx)
{
    if (idx >= PATTERNS)
        return;
    void *list = seq + SEQ_PATTERNS + idx * PATTERN_SIZE + PAT_LIST;
    if (seq[SEQ_REC] && tag == *(const uint32_t *)(seq + SEQ_ID)) {   /* the note REC recorded: stock's index */
        fw_list_set(list, event);
        return;
    }
    fw_list_set(list, event);
    fix_index(seq, idx, *(const uint32_t *)((const uint8_t *)event + EVENT_ID));
}

/* Note-seq vtable +0x5c (stock 0x0805c0f0): delete note `id` from pattern idx. */
void seq_del(uint8_t *seq, uint32_t id, unsigned idx)
{
    if (idx >= PATTERNS)
        return;
    fw_list_del(seq + SEQ_PATTERNS + idx * PATTERN_SIZE + PAT_LIST, id);
    if (!seq[SEQ_REC])                                    /* recording into it: stock's index, as seq_set (a note
                                                             recorded ahead of the playhead stays played) */
        fix_index(seq, idx, 0);
}
