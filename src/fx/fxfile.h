#ifndef FXFILE_H
#define FXFILE_H
#include <stdint.h>
#include "files/saveload.h"
#define FX_KNOBS 0x40u              /* a store of these: 32 for FX 1, 12 for FX 2 .. and room */
#define FX_SLOTS 12u
#define FXF_CLEAR 0x211f0c1eu        /* a 0x66's last word (munchi.cpp has it too) */
struct fxkept {                     /* one FX's settings and MOD slots */
    uint16_t n, mods;
    uint32_t e[2 * FX_KNOBS];
    uint32_t m[3 * FX_SLOTS];
};
struct fxf {                        /* in saveload.c's block, SL_FX */
    uint8_t undo, known, slot, _r;  /* bit slot: kept[slot] is what UNDO brings back; the folder was chosen; the save's */
    struct fxkept kept[4];
    char sel[4][64], dir[256];      /* the browser's: the entry each FX was left on, the folder */
};
_Static_assert(sizeof(struct fxf) <= SL_BYTES - SL_FX, "saveload.h: SL_FX");
struct fxf *fxf_of(int take);
int fx_snap(unsigned id);           /* saveload.c's six, as cf_* / sf_*. id: 0x200 | slot (0..3) */
void fx_write(void *prn);
int fx_read(const char *path, struct sl_res *r);
int fx_begin(unsigned id);
int fx_undo(unsigned slot);         /* GUI: 1 = done */
int fx_can_undo(unsigned slot);
void fx_forget(void);               /* a project load, New */
const char *fx_kind(unsigned slot); /* "Delay", "Plate" .., "Crusher", "Flanger" */
#endif
