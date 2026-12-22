/*
 * LFO 2 and LFO 3's state (lfo.c), in master.c's SDRAM block at LFO_OFFSET. A header so fxsend.c (bank 2: an FX send
 * moved by a pad's LFO 2 / 3) reads the values where lfo.c writes them; the layout is lfo.c's, unchanged.
 */
#ifndef LFO_H
#define LFO_H
#include <stdint.h>

struct lfo {
    uint32_t pad0;               /* a source is read at pointer + 4 */
    float value;
    uint32_t phase;
    float from, to;              /* Random / Drift: this cycle's value and the next */
    uint8_t wave, rate, trig, done;
    uint32_t offset;             /* as phase */
};
struct lfo_state {
    uint32_t magic;
    float bpm;
    uint32_t active;             /* bit pad * 2 + k: something is routed from it */
    uint32_t rng, scan, last;
    struct lfo l[16][2];
    struct route {
        uint16_t target;
        uint8_t slot, src;       /* src 5 / 6 = routed from LFO 2 / 3, 0 = a free record */
    } routes[16][8];             /* lfo_route: the pad's slots routed from an LFO */
    uint16_t full;               /* bit pad: more routes than records, its flags no longer clear */
};
_Static_assert(sizeof(struct lfo_state) <= 0x1000, "master.c gives the LFOs 0x1000 bytes");
#define LFO_MAGIC 0x4c464f73u    /* "LFOs" (3.5.m: slots added; was "LFO2") */
#define LFO_OFFSET 0x56800u      /* behind Prism's */

#endif
