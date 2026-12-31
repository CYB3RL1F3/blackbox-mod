/* Texture's Grain Size and Scatter as modulation targets (2.12), on a Clip or a Slicer pad: txmod.c. Part of struct pf
   (padfx.h): made and cleared with it, behind a bit of its own in the gate (PF_TXM). */
#ifndef TXMOD_H
#define TXMOD_H
#include "clips/clipspd.h"
#include "padfx/pad_mod.h"
enum { TXM_SIZE, TXM_SCAT, TXM_N };
static inline __attribute__((always_inline)) int txm_index(unsigned id)
{
    return id == P_TXSIZE ? TXM_SIZE : id == P_TXSCAT ? TXM_SCAT : -1;
}
struct txm_pad {
    struct pf_src base[TXM_N], lat[4];     /* the knobs, 0..1 (Size: 10 .. 200 ms); VEL, KEY, LFO 1, ENV of the note looked at */
    struct pf_par par[TXM_N];              /* stock's parameter objects: the knob, then the three slots (liverec_eng.c works on them) */
    struct pf_mail mail[3 * TXM_N];
    uint8_t nmail;                         /* (PF_BUSY: the GUI is writing the list) */
    uint8_t mods, note;                    /* the settings with a source; with one of the note's own four */
    uint8_t seqs;                          /* the slots with a MOD SEQ state, bit k x 3 + slot */
    uint8_t part, _r[3];                   /* the part of the pad the sources are of: 1 its Clip / Slicer, 2 its Sample; 0 none yet */
    uint32_t sig;
};
struct txm {
    uint16_t used;                         /* GUI: pads on Texture with a slot that is a source */
    uint16_t req;                          /* GUI: pads whose mail is new */
    uint32_t lfos;                         /* audio: LFO 2 / 3 they read, bit pad x 2 + k */
    struct txm_pad p[16];
};
struct pf;
void txm_init(struct pf *f);
/* GUI: pad p's slots on the two, and its knobs. on: it plays Texture. -> 1: it has a source (spd_want is told Grain Size 0) */
int txm_read(struct pf *f, uint8_t *j, unsigned p, const uint8_t *store, int on, int size, int scat);
void txm_lfos(const struct pf *f);                                           /* audio, a block with PF_TXM: first .. */
int txm_block(const uint8_t *engine, struct pf *f);                          /* .. and after every source has moved. -> 0: none left */
#endif
