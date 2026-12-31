/*
 * The Pads screen's playing state for Oscillator and Wavetable pads (flash bank 2 only). Original 1010music Blackbox,
 * firmware 3.1.9.
 *
 * Stock lights a pad's cell from a status table the engine keeps per SAMPLE (engine + 0x10bd0, 12 bytes an entry): each
 * audio block a pad's voices post their sample's progress (FUN_08055740: message 0x4a, the voice's source + 0x24 = its
 * handle), and the Pads tick (FUN_080b476c) looks the cell's pad up by the handle of the sample the app gave it
 * (FUN_0809a96c -> FUN_0804c9d8: app + 0x8a88 + row x 0x78 + col x 0x18, +4 or else +0). An Oscillator or Wavetable note
 * has neither: its fake source's handle is 0x240, which the engine's status update skips (0x080537b6: >= 0x240), and an
 * empty pad's handle is 0xffff (-100, idle). So the cell never lit for these notes, whatever played them.
 * Here: every block a note of ours sounds, wt_voice_read marks its pad (the audio task); the Pads tick's status setter
 * (padcol_draw.c, already bank 2's with b2_live) shows the cell playing while its pad is in the marks, wherever stock
 * found it idle. The marks are those of the newest block a note of ours sounded in, if that is the block just rendered or
 * the one before (a pad whose note ended a block ago stays lit only if no note of ours sounded in the last). A note
 * sounds exactly as long as stock calls its reader: from voice start to the voice's end (its Decay, Hold's end, Gate's /
 * Toggle's release through stock's envelope, a voice stolen), so the cell follows the note, whatever started it
 * (sequencer, pad, Keys, MIDI, Live Mode), each of Poly's voices. Two words, after struct wt_cache in the area
 * (WTA_PLAY, zeroed at boot with the rest).
 */
#ifndef WT_PLAY_H
#define WT_PLAY_H
#include <stdint.h>
#include "wavetable/wt.h"
#include "wavetable/wt_voice.h"

_Static_assert(sizeof(struct wt_cache) <= WTA_PLAY - WTA_CACHE && WTA_PLAY + 8u <= WTA_HEAP,
               "the playing marks sit between the cache and the handshake");

#define WT_PLAY_BLOCKS (*(volatile uint32_t *)0x2400a58cu) /* the engine's block count (wt_voice.c AUDIO_BLOCKS) */

/* Audio task, each block a note of ours sounds: its pad (engine id row << 8 | col) into this block's marks. The GUI
   cannot run inside the audio task, so it sees the two words as one. */
static inline void wt_play_mark(uint8_t *area, uint32_t pad_id)
{
    volatile uint32_t *p = (volatile uint32_t *)(area + WTA_PLAY);
    uint32_t b = WT_PLAY_BLOCKS, bit = 1u << ((pad_id >> 6 & 0xcu) | (pad_id & 3u));
    if (p[0] != b)
    {
        p[1] = bit;
        p[0] = b;
    }
    else
        p[1] |= bit;
}

/* GUI task: pad k (row x 4 + col) is in the marks of the newest block a note of ours sounded in, and that block is the
   one just rendered or the one before. Older marks are stale (their notes ended): a block is 2.7 ms, so the cell goes
   dark within one of the note's end. A block that comes in between the reads only makes the marks newer. */
static inline int wt_play_sounds(const uint8_t *area, unsigned k)
{
    const volatile uint32_t *p = (const volatile uint32_t *)(area + WTA_PLAY);
    uint32_t b = p[0];
    return WT_PLAY_BLOCKS - b <= 1u && (p[1] >> k & 1u);
}

#endif
