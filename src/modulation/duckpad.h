/*
 * EXP1 / EXP2 / PUMP / LINR on a chosen trigger pad (2.7, the MOD page's Pad row). Pad 1 keeps stock's global codes
 * (duck.c: 0x12 EXP1, 0x11 EXP2, 0x10 PUMP, 0xf LINR; preset.xml mod4 .. mod1), so a project saved before keeps its
 * codes and its sound. Pads 2..16 are the codes 0x1000 | shape << 4 | pad (pad 1..15 = pads 2..16, row * 4 + col),
 * saved as mod<k>p<N> (seqpage.c), each with its own envelope in bank 2 (seqsrc.c). Bank 2 only: without it no Pad row
 * and no such code (the loader reads mod<k>p<N> as stock does: an unknown name, the slot "none").
 */
#ifndef DUCKPAD_H
#define DUCKPAD_H
#include <stdint.h>

#define DP_SRC 0x1000u
#define DP_IS(c) (((uint32_t)(c) & 0xffc0u) == DP_SRC)  /* 0x1000..0x103f: no stock, LREC (0x2000..), SEQ (0x4000..) or
                                                           CC (0x8000..) code */
#define DP_SHAPE(c) (((uint32_t)(c) >> 4) & 3u)         /* 0 EXP1, 1 EXP2, 2 PUMP, 3 LINR (duck.c's order) */
#define DP_PAD(c) ((uint32_t)(c) & 15u)                 /* 0..15 = pads 1..16 (row * 4 + col) */
#define DP_GLOBAL(s) (0x12u - (uint32_t)(s))            /* the shape's stock code: pad 1's */
#define DP_IS_GLOBAL(c) ((uint32_t)(c) - 0xfu <= 3u)    /* 0xf..0x12: a duck shape on pad 1 */
#define DP_CODE(s, p) ((p) ? DP_SRC | (uint32_t)(s) << 4 | (uint32_t)(p) : DP_GLOBAL(s))
#endif
