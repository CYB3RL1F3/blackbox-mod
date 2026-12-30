/* A pad's Reverse (POS) as a modulation target (2.11): the state, revmod.c's. Part of struct pf (padfx.h includes this file
   once its own types are there): made and cleared with it, asked for the same way (pf_ask), behind the same gate. */
#ifndef REVMOD_H
#define REVMOD_H
#include "slip.h"

#define P_REVERSE 0x6cu                    /* stock's setting. A Clip's and a Slicer's slots are on it too: their rows are .. */
#define P_CREV 0x186u                      /* .. a Clip's own Reverse, "cliprev": stock's is still On in a Clip that was a Sample pad
                                              with Reverse On, where nothing ever played it; and Direction (slicedir.h P_DIR) */

struct rv_pad {
    struct pf_src row;                     /* the pad's Reverse row, 0 or 1 */
    struct pf_par par;                     /* stock's parameter object: the row, then the three slots (liverec_eng.c works on it) */
    uint8_t kind[4];                       /* slot s: KIND_* (revmod.c) */
    uint8_t need;                          /* a slot reads something of the note's own: VEL, KEY, LFO 1, ENV */
    uint8_t part;                          /* the part of the pad the sources are of: 1 its Sample, 2 its Clip / Slicer; 0 none yet */
    uint8_t seqs;                          /* the slots with a MOD SEQ state of seqsrc.c's */
    uint8_t mode;                          /* the pad's mode as last read (GUI) */
    uint8_t moves;                         /* HELD: LFO 1 .. 3 on it, by an Amount: a note can wait for it (revmod.c); else 0 */
    uint8_t nmail;                         /* the GUI's list of slots, taken by the audio task when req has the pad (PF_BUSY: being written) */
    struct pf_mail mail[3];
    uint32_t sig;                          /* the slots as last read (GUI) */
    uint8_t *A;                            /* the pad's Sample part in the engine */
};
struct rv {
    uint16_t pads;                         /* audio: pads with a slot bound */
    uint16_t req;                          /* GUI: pads whose mail is new */
    uint16_t held;                         /* GUI: pads whose store has a slot on Reverse: it stays awake for them */
    uint16_t _r;
    uint32_t lfos;                         /* audio: LFO 2 / 3 they read, bit pad x 2 + k */
    uint32_t beat;                         /* audio: blocks */
    const uint8_t *engine;
    struct slip_bank slip;                 /* audio: Clip and Slicer pads (stretch_dsp.c slip_read) */
    uint32_t num[32];                      /* the engine's voices: the note (its number) .. */
    uint8_t side[32], age[32];             /* .. whose side this is (1: backwards), the blocks it has sounded (3: or more), + HELD .. */
    struct rv_pad p[16];
};
struct pf;
struct lfo;
void rv_init(struct pf *f);                                                  /* GUI: a new state */
void rv_read(struct pf *f, uint8_t *j, unsigned p, const uint8_t *store);    /* GUI: pad p's slots on Reverse, and its row */
int rv_post(void *bus, uint32_t cell, uint32_t id, int32_t value, int32_t a, int32_t b);     /* GUI: insedit.c, the row was set */
void rv_lfos(const struct pf *f);                                            /* audio, a block with PF_REV: first .. */
void rv_block(const uint8_t *engine, struct pf *f);                          /* .. and after every source has moved */
void rv_find(const struct pf *f, uint32_t pad_id, int note, int vel, const uint8_t *voice);      /* audio: a note starts (wt_find_b2) */
/* audio: a Clip / Slicer pad p (B: that part of it), its layer L's note (y), now, or as it starts (start; a Slicer: each slice):
   1 backwards. A Slicer has no Reverse row: 0 is the slice's own Direction */
int rv_side(unsigned p, const uint8_t *B, unsigned L, struct slip_lay *y, int start);
int slip_pad(void *mem, uint32_t beat, unsigned p, uint8_t *B, int on);      /* stretch_dsp.c: such a pad is ours (on), or no more; 1: not
                                                                                yet. B 0: it plays with its Sample part, at once */
/* GUI: the row of a pad that has no sample part: a Clip's Reverse (rv_row: insedit.c, by hand or by a CC), a Slicer's Direction turned
   by hand (rv_dir: chopmode_b2.c), 1 Reversed */
void rv_row(uint32_t cell, int32_t value);
void rv_dir(const uint8_t *store, int reversed);
#endif
