/* A Granular pad's grain settings (2.12): Size, Density, Scatter, Window, Pan Rnd as modulation targets, and seven settings of the
   mod's own: Freeze, Scan, Pitch Rnd, Level Rnd, Spacing Rnd, Scan Glide, Pitch Mode. grain.c. Part of struct pf
   (padfx.h): made and cleared with it, behind the same gate (PF_GRN). */
#ifndef GRAIN_H
#define GRAIN_H
#include "padfx/pad_mod.h"

enum { GR_SIZE, GR_DENS, GR_SCAT, GR_WIN, GR_PAN,                                               /* stock's */
       GR_FREEZE, GR_SCAN, GR_PITCH, GR_LEVEL, GR_SPACE, GR_GLIDE, GR_MODE, GR_N };
#define GR_OWN GR_FREEZE                   /* the first of ours */
#define GR_MODES 8
static const uint16_t gr_ids[GR_N] = {0x17c, 0x180, 0x17e, 0x5b, 0x17f, 0xa9, 0xaa, 0xaf, 0x9e, 0xb2, 0x116, 0x5a};
extern const char *const gr_xml[GR_N];     /* (0: stock's) */
static inline __attribute__((always_inline)) int gr_index(unsigned id)
{
    switch (id) {
    case 0x17c: return GR_SIZE;
    case 0x180: return GR_DENS;
    case 0x17e: return GR_SCAT;
    case 0x05b: return GR_WIN;
    case 0x17f: return GR_PAN;
    case 0x0a9: return GR_FREEZE;
    case 0x0aa: return GR_SCAN;
    case 0x0af: return GR_PITCH;
    case 0x09e: return GR_LEVEL;
    case 0x0b2: return GR_SPACE;
    case 0x116: return GR_GLIDE;
    case 0x05a: return GR_MODE;
    }
    return -1;
}
/* one test for most ids that are none of the twelve: a word that has a bit for the low five of each */
#define GBIT(id) (1u << (((id) - 1u) & 31u))
#define GIDS (GBIT(0x17c) | GBIT(0x180) | GBIT(0x17e) | GBIT(0x5b) | GBIT(0x17f) | GBIT(0xa9) | GBIT(0xaa) | GBIT(0xaf) | GBIT(0x9e) | GBIT(0xb2) | GBIT(0x116) | GBIT(0x5a))
static inline __attribute__((always_inline)) int gr_maybe(unsigned id) { return (int)(GIDS >> ((id - 1u) & 31u) & 1u); }
static inline __attribute__((always_inline)) int gr_ours(unsigned id) { return gr_index(id) >= GR_OWN; }

struct gr_pad {
    struct pf_src base[GR_N], lat[4];      /* the knobs, 0..1 (Mode: its number); VEL, KEY, LFO 1, ENV of the note looked at */
    struct pf_par par[GR_N];               /* stock's parameter objects: the knob, then the three slots (liverec_eng.c works on them) */
    struct pf_mail mail[12];
    uint8_t nmail;
    uint8_t turned;                        /* audio: Density was turned since the last block (grain.c A TURN OF DENSITY) */
    uint8_t _r[2];
    uint16_t mods, note;                   /* the settings with a source; with one of the note's own four */
    uint32_t sig;
    uint32_t seqs[2];                      /* the slots with a MOD SEQ state, bit k x 3 + slot */
    int32_t gap, count;                    /* what stock made of the Density knob (its own two fields are parked: grain.c THE MARK) */
};
struct gr_voice {
    uint32_t num;                          /* the note it is of */
    int32_t t;                             /* frames from the block's start to the next grain's */
    int32_t b;                             /* .. the first of its cycle: it starts at b + n x cyc / count */
    int32_t cyc, size, gap;
    uint8_t n, count, _r[2];
    float dens;                            /* Density as last worked out (-1: none yet) */
    float scan, good;                      /* Scan, glided; the last one whose sound was loaded */
};
struct gr {
    uint16_t used;                         /* GUI: pads whose grains are ours: a setting of ours that does something, or a slot */
    uint16_t req;                          /* GUI: pads whose mail is new */
    uint16_t on;                           /* audio: pads marked (grain.c THE MARK) */
    uint16_t held;                         /* GUI: pads whose store has any of it */
    uint32_t lfos;                         /* audio: LFO 2 / 3 they read, bit pad x 2 + k */
    uint32_t rng;
    uint8_t *A[16];                        /* audio: the pads marked, their Sample part */
    struct gr_pad p[16];
    struct gr_voice v[32];
};
struct pf;
void gr_init(struct pf *f);
int gr_read(struct pf *f, uint8_t *j, unsigned p, const uint8_t *store);      /* GUI: -> its store has any of it */
void gr_lfos(const struct pf *f);                                            /* audio, a block with PF_GRN: first .. */
void gr_block(const uint8_t *engine, struct pf *f);                          /* .. and after every source has moved */
void gr_find(const struct pf *f, uint32_t pad_id);                           /* audio: a note starts (wt_find_b2) */
int gr_has(const uint8_t *store);
void gr_register(void *table);
int gr_heard(const struct pf *f, unsigned p, unsigned k, int *out);          /* GUI: a setting with a source, as heard */
#endif
