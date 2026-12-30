/* A Clip's (and a Slicer's) Reverse, live (2.11): stretch_dsp.c slip_read's state, part of revmod.h's struct rv.
   Stock goes on moving the clip's place in time, v: its slices, Beat Sync, Loop, Launch Quant and its end stay its own. While
   Reverse is on, what sounds is the file's frame c - v, wrapped inside the clip. */
#ifndef SLIP_H
#define SLIP_H
#include <stdint.h>

struct slip_map {
    int32_t c, s, e, q0;         /* the centre; the clip's first frame and its end; no loop-point smoothing before frame q0 of v */
    uint8_t on, tag;             /* 1: backwards; which of the two model slots of the segment is its own (stretch_dsp.c str_clip_m) */
};
struct slip_seg {
    struct slip_map now, was;    /* what sounds; what it fades from */
    int32_t w;                   /* frames of the fade done */
    uint8_t fading, _r[3];
};
struct slip_lay {                /* a layer's note: when it started, and its slices to come */
    uint32_t note, on;
    int32_t c;
    uint32_t beat;               /* revmod.c rv_side: the block it (a Slicer: its slice) started in, .. */
    uint8_t held, side, row, _r; /* .. it stays on `side` while its slots are at 0, and the row what it was (held 2: for its first
                                    SETTLE blocks whatever they are) */
};
struct slip_pad { struct slip_lay lay[2]; struct slip_seg g[4]; };
struct slip_bank {
    uint32_t beat;               /* audio blocks */
    struct slip_pad p[16];
    float mix[2][128];           /* a fade: the read it comes from */
};
#endif
