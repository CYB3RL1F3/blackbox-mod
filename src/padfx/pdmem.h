/*
 * The pads' delays (2.9): where their lines live (pdmem.c). Flash bank 2, audio task only.
 *
 * MEMORY. No allocation at all: the XY page's effects hold two Repeaters (stock FUN_0806ccf8), each with 3,840,000 bytes of
 * lines, the second only for the 256 frames when FX A goes Repeater -> another -> Repeater. At the first sound sent into a pad's
 * delay in a session the Repeater that is idle is pointed at the other one's lines, and its own 3.84 MB become the pads' pool.
 * Until then nothing has moved. Free memory, the biggest project that loads, Wavetables and LIVE REC: as before.
 *
 * A LINE IS ONLY ITS SOUND: a list of chunks of 1,024 stereo frames (4 KB, 21 ms) in time order, each with the block it starts
 * at and a bit per 128-frame block that sounds. A block whose frames are all 0 in 16 bits is not stored: no chunk is taken for
 * it, and it reads back as 0. So the time is always the one asked, however long (8 bars at 40 BPM is 48 s): it costs no memory,
 * the sound in it does. No table of the window, nothing to clear: the noise the memory holds at power-on is never read.
 *
 * NO ON / OFF: a line exists while it holds sound. Send above 0 and a sound: its first chunk. Send at 0: nothing goes in, the
 * line rings out, each chunk goes back once it has played. A Send that crosses 0 many times a second changes nothing here.
 *
 * WHEN IT IS NEARLY FULL (PD_LOW chunks left), in this order: the tail of the pad whose Send is at 0 and that has had no new
 * sound for longest (a second at least) fades out over a block and gives its chunks; then new sound is no longer sent into the
 * delay (pd_gate: the send goes to 0 over a block, the next note tries again). The chunks left are for the repeats already
 * playing, whose loop goes on, and a pad whose own chunks are coming back may use as many: a pattern that fits keeps going
 * whatever the others ask. The dry sound and the time never change.
 */
#ifndef PDMEM_H
#define PDMEM_H
#include <stdint.h>

#define PD_PADS 16u
#define PD_BLOCK 128u            /* the audio block */
#define PD_CHUNK_LOG 10u
#define PD_CHUNK_BLK (1u << (PD_CHUNK_LOG - 7u))
#define PD_CHUNK_BYTES (4u << PD_CHUNK_LOG)
#define PD_CHUNKS 934u
#define PD_BYTES 3840000u
#define PD_STATE_BYTES (PD_BYTES - PD_CHUNKS * PD_CHUNK_BYTES)
#define PD_LOW 32u               /* kept for the repeats that play: two a pad */
#define PD_REOPEN 24u            /* over it, a sound that was shut out in its middle comes back: half a second */
#define PD_STILL 375u            /* a second, in blocks */
#define PD_NONE 0xffffu

struct pd_chunk {
    uint32_t at;                 /* the block (of its line) it starts at */
    uint16_t next, _r;           /* the line's next one, or the next free one */
    uint32_t ex;                 /* 4 bits for each of its blocks: 0 = silent, else its scale (padfx_dsp.c's, 1..15) */
};
struct pd_line {
    uint32_t w;                  /* blocks written (only differences count) */
    uint32_t frames;             /* the time, in frames: what is older goes back */
    uint32_t idle;               /* blocks since a new sound last went in */
    uint32_t from;               /* what is older was given back */
    uint16_t head, tail, held;   /* its chunks, oldest first; how many */
    uint16_t lost;               /* blocks the screen still says that sound was left out */
    uint8_t gate, credit, since; /* pd_gate's; chunks of its own that came back, blocks since */
    uint8_t dying, hole, edge;   /* dying: fade the output to 0 over the block, then pd_drop; edge: it sounded before `from` */
    uint16_t mid;                /* a second read point nearer than `frames`: the chunk it is in (pd_read's cur) */
};
struct pd_pool {
    uint8_t *chunks;
    uint16_t free, nfree;
    uint16_t tails;              /* a bit per pad that rings with its Send at 0 */
    uint16_t cut, holes, _r;     /* tails cut; blocks of a repeat lost with not one chunk left (figures for the tests) */
    struct pd_line line[PD_PADS];
    struct pd_chunk c[PD_CHUNKS];
    int16_t zero[2u * PD_BLOCK], sink[2u * PD_BLOCK];
};
_Static_assert(sizeof(struct pd_pool) <= PD_STATE_BYTES, "the state fits in what the chunks leave");

struct pd_pool *pd_make(void);                                            /* once: the address is padfx_dsp.c's to keep. 0: not now */
void pd_time(struct pd_pool *p, unsigned pad, uint32_t frames);            /* always the one asked. A shorter one forgets the rest (call it when the
                                                                              read point has arrived); a longer one at once: silence until the kept sound */
void pd_drop(struct pd_pool *p, unsigned pad);                             /* all of it, at once */
/* once a block, before the pad's loop: may its sound go into the delay? Bit 0: the send's gain at the block's end is its knob's
   (else 0); bit 1: at its start too, no ramp (it was silent until now) */
unsigned pd_gate(struct pd_pool *p, unsigned pad, int sounds, int send);
/* the 128 frames `delay` ago (128 at least, the line's `frames` at most): na of them at a, the rest at b. Returns a's scale | b's << 8;
   0: all silent (both read as 0) */
/* cur: 0 = looked for from the oldest chunk; else where to start, and where it was found (PD_NONE: from the oldest): a point that
   only moves forward then never walks the list */
unsigned pd_read(struct pd_pool *p, unsigned pad, uint32_t delay, const int16_t **a, unsigned *na, const int16_t **b, uint16_t *cur);
int16_t *pd_write(struct pd_pool *p, unsigned pad);                        /* where this block's 128 frames go */
void pd_wrote(struct pd_pool *p, unsigned pad, unsigned ex);               /* they are there, at this scale; 0: silent, nothing was written */
#define PD_RINGS(p, pad) ((p)->line[pad].head != PD_NONE)                  /* 0 and Send at 0: nothing to do for this pad */
#define PD_FULL(p, pad) ((p)->line[pad].lost != 0u)                        /* the screen: DELAY FULL (counted down by pfx_tick) */
#endif
