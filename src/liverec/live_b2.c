/*
 * Live Mode's note handling (flash bank 2): the MIDI Seq channel plays the pad selected on the Pads screen. Original
 * 1010music Blackbox, firmware 3.1.9. From upstream pull request #31 (its design and history: live.c). Leaf code: it
 * calls only stock, at a fixed address (the bus post), and reads the settings store itself (seq_live).
 *
 * The hook (live_thunk.S) hands over only note ons / note offs, and of those only the ones on the MIDI Seq channel, or
 * any while a note Live Mode started is held. What goes to the bus:
 *   - a note on, on the MIDI Seq channel, Live Mode On and a pad selected: the pad's note on (and nothing to stock);
 *   - the release of a note Live Mode started, on the channel it started on: the pad's note off, and nothing more
 *     while Live Mode still owns that channel (On, and it is the MIDI Seq channel: stock never had the note on).
 *     Otherwise (Live Mode switched Off, MIDI Seq changed or None) the release also goes to stock, as JOEBOX 2 has it;
 *   - everything else: to stock, untouched.
 */
#include <stdint.h>
#include "liverec/live.h"

#define FN(addr) ((addr) | 1u)
typedef void (*post_fn)(void *engine, const void *event);
#define fw_post          ((post_fn)FN(0x080518dc))

#define APP              ((const uint8_t *)0x24020088u)
#define APP_CELL         0x14     /* u16: the selected cell, layer << 8 | row << 4 | col */

#define MSG_PAD_ON  0x42
#define MSG_PAD_OFF 0x43

#define S ((volatile struct live_state *)LIVE_STATE)

/* Backup SRAM: clock on, backup-domain writes allowed (what od.c's bkp_enable does; bank 2 cannot call it) */
#define RCC_AHB4ENR      (*(volatile uint32_t *)0x580244e0u)
#define BKPRAMEN         (1u << 28)
#define PWR_CR1          (*(volatile uint32_t *)0x58024800u)
#define DBP              (1u << 8)

static void bkp_on(void)
{
    if (!(RCC_AHB4ENR & BKPRAMEN)) {
        RCC_AHB4ENR |= BKPRAMEN;
        (void)RCC_AHB4ENR;
    }
    if (!(PWR_CR1 & DBP))
        PWR_CR1 |= DBP;
}

static void forget(void)
{
    for (int i = 0; i < 4; i++)
        S->held[i] = 0;
    S->tag = LIVE_MAGIC;                         /* channel byte 0: none held */
}

static void ensure(void)       /* after bkp_on */
{
    uint32_t tag = S->tag;
    if ((tag & ~0xffu) != LIVE_MAGIC || (tag & 0xffu) > 16)
        forget();
}

static int held(unsigned note)
{
    return (S->held[note >> 5] >> (note & 31)) & 1;
}

static unsigned held_pad(unsigned note)
{
    return (S->pad[note >> 1] >> ((note & 1) * 4)) & 0xf;
}

/* The pad note message, written a word at a time: a `= {0}` would have the compiler call memset, which is bank 1's */
static void post_pad(void *engine, int type, unsigned pad, unsigned note, unsigned velocity)
{
    uint32_t m[6];
    m[0] = (uint8_t)type;                        /* type, then 7 bytes of 0 */
    m[1] = 0;
    m[2] = (pad & 3) | (pad >> 2) << 8;          /* col | row << 8, layer 0 */
    m[3] = note;
    m[4] = velocity;
    m[5] = 1;                                    /* keyed 1 (play at `note`), tag 0 */
    fw_post(engine, m);
}

/* The first entry in [e, end) with this id (end if none), four a turn */
static const uint8_t *find(const uint8_t *e, const uint8_t *end, unsigned id)
{
    for (; end - e >= 32; e += 32) {
        if (*(const uint16_t *)e == id)
            return e;
        if (*(const uint16_t *)(e + 8) == id)
            return e + 8;
        if (*(const uint16_t *)(e + 16) == id)
            return e + 16;
        if (*(const uint16_t *)(e + 24) == id)
            return e + 24;
    }
    while (e < end && *(const uint16_t *)e != id)
        e += 8;
    return e;
}

/* MIDI Seq (0x79) and Live Mode (0x1f0) in ONE walk of the settings store: to the first entry with either id, then on
   from there for the other one only. Each is its FIRST entry (0 when absent), what two calls of stock's get
   FUN_08093e9c answer - without the second walking again past 0x79 to 0x1f0 (the 4th and the 47th of the 82 entries a
   booted unit holds). Bit 0: `ch` is the MIDI Seq channel (never with None, 0); bit 1: Live Mode On. */
#define SEQ_CH  1u
#define LIVE_ON 2u
__attribute__((noinline)) static unsigned seq_live(unsigned ch)
{
    const uint8_t *e = *(const uint8_t *const *)((const uint8_t *)SETTINGS + 4);
    const uint8_t *end = e + 8u * *(const uint16_t *)((const uint8_t *)SETTINGS + 0xa);
    int32_t v[2] = {0, 0};                       /* MIDI Seq, Live Mode */
    for (; e < end; e += 8) {
        unsigned id = *(const uint16_t *)e;
        if (id == PARAM_MIDI_SEQ || id == PARAM_LIVE)
            break;
    }
    if (e < end) {
        unsigned other = *(const uint16_t *)e ^ PARAM_MIDI_SEQ ^ PARAM_LIVE;
        v[other == PARAM_MIDI_SEQ] = *(const int32_t *)(e + 4);
        e = find(e + 8, end, other);
        if (e < end)
            v[other == PARAM_LIVE] = *(const int32_t *)(e + 4);
    }
    return ((uint32_t)v[0] == ch + 1 ? SEQ_CH : 0u) | (v[1] == 1 ? LIVE_ON : 0u);
}

/* live_thunk.S's hook on the MIDI parser's bus post (bl @0x0804cbf0), with bank 2 live */
void live_post_b2(void *engine, const struct live_event *ev)
{
    unsigned note = ev->note, ch = ev->a;
    int on = ev->type == EV_NOTE_ON && ev->velocity != 0;
    bkp_on();
    ensure();
    if (note > 127 || ch > 15) {
        fw_post(engine, ev);
        return;
    }
    if (!on) {                                   /* note off, or note on at velocity 0 */
        if (S->tag == (LIVE_MAGIC | (ch + 1)) && held(note)) {
            S->held[note >> 5] &= ~(1u << (note & 31));
            if (!(S->held[0] | S->held[1] | S->held[2] | S->held[3]))
                S->tag = LIVE_MAGIC;             /* none held: the hook's quick look lets notes by */
            post_pad(engine, MSG_PAD_OFF, held_pad(note), note, 0);
            if (seq_live(ch) == (SEQ_CH | LIVE_ON))
                return;                          /* Live Mode's own key: stock never had its note on */
        }
        fw_post(engine, ev);                     /* stock's, as JOEBOX 2 posts it */
        return;
    }
    unsigned cell = *(const volatile uint16_t *)(APP + APP_CELL);
    if (seq_live(ch) != (SEQ_CH | LIVE_ON) || cell > 0x33 || (cell & 0xf) > 3) {
        fw_post(engine, ev);                     /* Off, another channel, or the selection is not one of the 16 pads */
        return;
    }
    uint32_t tag = S->tag;
    if (tag != (LIVE_MAGIC | (ch + 1))) {
        if (tag != LIVE_MAGIC)                   /* notes held on another channel (MIDI Seq moved with keys down): */
            for (unsigned n = 0; n < 128; n++)   /* end them, the table follows this channel from now on */
                if (held(n))
                    post_pad(engine, MSG_PAD_OFF, held_pad(n), n, 0);
        forget();
        S->tag = LIVE_MAGIC | (ch + 1);
    }
    unsigned pad = (cell >> 4) * 4 + (cell & 0xf), shift = (note & 1) * 4;
    if (held(note))                              /* the same key again before its release: end the old one first */
        post_pad(engine, MSG_PAD_OFF, held_pad(note), note, 0);
    S->pad[note >> 1] = (uint8_t)((S->pad[note >> 1] & ~(0xfu << shift)) | pad << shift);
    S->held[note >> 5] |= 1u << (note & 31);
    post_pad(engine, MSG_PAD_ON, pad, note, ev->velocity);
}
