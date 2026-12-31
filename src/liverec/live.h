/* Live Mode (upstream pull request #31): what live.c (bank 1) and live_b2.c (bank 2) share. live_thunk.S (the hook,
   bank 1) repeats LIVE_STATE, SETTINGS and PARAM_MIDI_SEQ and reads the tag's low byte. */
#ifndef LIVE_H
#define LIVE_H
#include <stdint.h>

#define PARAM_LIVE       0x1f0    /* free in stock and in the mod, and not special-cased by stock's cell get / set */
#define PARAM_MIDI_SEQ   0x79     /* "MIDI Seq:" None, Ch 1 .. 16 */
#define SETTINGS         ((const void *)(0x24020088u + 0x8c90u))   /* the app's global settings store */
#define EV_NOTE_ON       5        /* the MIDI parser's bus events */
#define EV_NOTE_OFF      6

struct live_event {               /* the engine bus entry: 24 bytes */
    uint8_t type, _r[7];
    uint32_t a;                   /* MIDI: channel. pad message: col | row << 8 | layer << 16 */
    uint32_t note;
    uint32_t velocity;
    uint16_t keyed, tag;          /* pad message: 1 = play at `note` (0 = the pad's own pitch); tag 0 */
};
_Static_assert(sizeof(struct live_event) == 24, "the engine bus entry is 24 bytes");

/* Backup SRAM 0x38800a98..0x38800aff was free (fxout.c's state ends at 0x38800a97, FX2_OBJ starts at 0x38800b00; the
   PR's 0x38800990 is the delay type Motion's state, munchi.cpp MOTION_ST). This takes 0x38800aa0..0x38800af3; the two
   gaps either side (0x38800a98, 8 bytes, and 0x38800af4, 12 bytes) are the reverb High Cut's state (fx2_room.c). */
struct live_state {
    uint32_t tag;                 /* LIVE_MAGIC | the MIDI channel + 1 the held notes started on (low byte; 0: none is
                                     held). live_register zeroes it at every boot: backup SRAM outlives a reset, and
                                     no note held before one is still sounding after it */
    uint32_t held[4];             /* a bit per note: started by Live Mode and not released yet */
    uint8_t pad[128 / 2];         /* the pad index (row * 4 + col) each held note was started on, a nibble per note */
};
#define LIVE_STATE 0x38800aa0u
#define LIVE_MAGIC 0x32564c00u    /* "LV2" over the channel byte (the first layout's "LIV1" is not valid any more) */
_Static_assert(LIVE_STATE + sizeof(struct live_state) <= 0x38800b00u, "live state runs into FX2_OBJ");
_Static_assert(LIVE_STATE >= 0x38800a98u, "live state runs into fxout's");

/* bank 2, with bank 2 live: a note on / note off on the MIDI Seq channel, or any while Live Mode holds a note. It
   switches backup SRAM on before it touches the table. */
void live_post_b2(void *engine, const struct live_event *ev);

#endif
