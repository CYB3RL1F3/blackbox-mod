/* What a pad's settings have in common as modulation targets: the pad's filter and delay (padfx.h), Reverse (revmod.h), a Granular
   pad's grains (grain.h), Texture's knobs (txmod.h). */
#ifndef PAD_MOD_H
#define PAD_MOD_H
#include <stdint.h>

struct pf_src { uint32_t _r; float v; };       /* a source is read at pointer + 4 */
struct pf_par {                                /* stock's parameter object (FUN_0806fcd4 / FUN_0806fb30) */
    struct { const void *src; float amt; } e[4];
    uint8_t ord[4];
    uint32_t n;
    float lo, hi, last;
};
_Static_assert(sizeof(struct pf_par) == 0x34, "stock's parameter object");
struct pf_mail { uint16_t code; uint8_t k, slot; int32_t amt; };
#define PF_BUSY 0x80u                          /* in the count of a list of pf_mail: the GUI is writing the list */
#endif
