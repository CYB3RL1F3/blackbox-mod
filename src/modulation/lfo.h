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
/* the rest of the 0x1000 bytes (2.7): fxsend.c's MOD sequences to look at in + 0x5c0 .. 0x600 (WAT_OFFSET), seqsrc.c's
   pad envelopes at + 0x600 (0x318 bytes), fxsend.c's list of places at + LFO_WL (WL_OFFSET) and what it keeps at + 0xc00
   (WC_OFFSET), ccvis.c's grey needle cache in the last 0x180 */
#define LFO_WL 0x918u
#define LFO_GREY_OFFSET (LFO_OFFSET + 0xe80u)
#define LFO_GREY_BYTES 0x180u
_Static_assert(LFO_GREY_OFFSET - LFO_OFFSET + LFO_GREY_BYTES <= 0x1000u && sizeof(struct lfo_state) <= 0x600u,
               "ccvis.c's grey cache stays in the LFOs' 0x1000 bytes, behind lfo.c's state");

#endif
