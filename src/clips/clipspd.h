/*
 * Clip Speed, and the two knobs of Stretch's Texture (2.12): the settings, and what the parts say to each other.
 *   clipspd_ui.c     the names, the rows of the POS page, an edit (GUI task)
 *   padfx.c          read_pad: a pad's settings, as they are now, to the audio side; they are in no pad's list while at rest
 *   clipspd.inc      the audio side (in stretch_dsp.c)
 *   seqsrc.c         tick_mac: once a block, while the gate's PF_SPD is up
 *   txmod.c          the slots on Grain Size and Scatter
 * No pad with a Speed and none on Texture: nothing of it runs.
 */
#ifndef CLIPSPD_H
#define CLIPSPD_H
#include <stdint.h>

#define P_CSPEED 0x4fu                /* "clipspeed", a Clip's: its place in x1/4 x1/3 x1/2 x2/3 x3/4 x1 x3/2 x2 x3 x4 */
#define P_TXSIZE 0x6fu                /* "clipsize": a grain's length, ms */
#define P_TXSCAT 0x12cu               /* "clipscat": how far from its place a grain may start, 0.1 % of its length */
#define SPD_STEPS 10
#define SPD_X1 5
#define TX_SIZE 60                    /* as New leaves them */
#define TX_SIZE_MIN 10
#define TX_SIZE_MAX 200
#define TX_SCAT 200
#define TX_SCAT_MAX 1000
static inline __attribute__((always_inline)) int spd_id(unsigned id) { return id == P_CSPEED || id == P_TXSIZE || id == P_TXSCAT; }
static inline __attribute__((always_inline)) int32_t spd_def(unsigned id)     /* at rest (any other id: 0) */
{
    return id == P_CSPEED ? SPD_X1 : id == P_TXSIZE ? TX_SIZE : id == P_TXSCAT ? TX_SCAT : 0;
}

/* GUI task: pad p's Speed (SPD_X1 on any pad but a Clip) and Stretch (0 on any but a Clip or a Slicer), its two knobs; heard from
   the next block. ms 0: they have a source, a grain asks txmod.c. -> 1: it has a Speed, or it is on Texture (the caller opens the
   gate) */
int spd_want(unsigned p, int speed, int model, int ms, int scat);
/* audio (txmod.c): the two as a grain of pad p is born. B: the pad's Clip / Slicer part, seg: the segment it is of */
void txm_now(unsigned p, const uint8_t *B, const uint8_t *seg, uint16_t *ms, uint16_t *scat);
int spd_tick(void);                   /* audio, once a block before the pads play. -> 0: nothing of it is left */
void spd_register(void *table);
int32_t spd_setting(const uint8_t *cell, unsigned id);      /* GUI: one of the three as pad `cell` has it, in its list or at rest */
void spd_rows(void *list, const void *cell, int clip);
void spd_edit(uint32_t cell, unsigned id, int32_t value);
#endif
