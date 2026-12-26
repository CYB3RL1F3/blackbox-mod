/* Ratchets in the PADS / KEYS / MIDI sequencers.
 *
 * A note event (0x18 B) keeps the number of hits in its spare word +0x14:
 * 2, 4 or 8. Any other value is a plain note, for playing and for drawing.
 * The XML attribute is stock's "value2", which already names that word for
 * automation events. Without BBEXTRA the word is kept on load and save, and
 * the note plays as one plain note.
 *
 * At Step Len 1/64 the most is 4 hits: a stored 8 plays and draws as 4.
 */
#ifndef RATCHET_H
#define RATCHET_H

#define RT_FIELD 0x14   /* byte offset of the hit count in a note event */
#define RT_MAX   8u
#define RT_MAX64 4u     /* the most hits at Step Len 1/64 */
#define RT_STEPLEN_1_64 14u   /* Step Len's 1/64: the last of the 15 entries of 0x080eca6c */

/* non-zero when a Step Len index is 1/64: the player (the playing pattern's +0) and the drawing and knob (the
   sequence's setting 0x85) both ask this, so they always agree */
static inline int rt_step_1_64(unsigned steplen)
{
    return steplen >= RT_STEPLEN_1_64;
}

/* hits for a stored word; step_1_64 is non-zero when the sequence's Step Len is 1/64 */
static inline unsigned rt_hits(unsigned w, int step_1_64)
{
    unsigned n = (w == 2u || w == 4u || w == 8u) ? w : 1u;
    if (step_1_64 && n > RT_MAX64)
        n = RT_MAX64;
    return n;
}

#endif
