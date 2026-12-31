/*
 * PGM Out and PGM Ch (pgm.h): a MIDI Program Change out, 0xC0 | channel - 1, program - 1. Bank 2, leaf code (it calls only
 * stock, at fixed addresses), the GUI task's but for pgm_load. Nothing of it runs in an audio block.
 *
 * WHEN. pgm_look, once a GUI frame, compares the open project's two values with what was sent last:
 *  - a project arrives (a load; the one opened at power-on, when nothing was sent yet) with another value: sent on that
 *    frame, once. The same value as the last one sent: nothing;
 *  - a row is turned: sent once the knob has rested PGM_REST ms. The rows move one step a detent and detents of one turn
 *    come closer than that, so a turn from 1 to 90 sends 90 and no other: the synth loads one sound, not 90, and no more
 *    than five messages of 2 bytes a second can leave, however the knob is turned. The value it rests on always goes, even
 *    if it is the last one sent, so one step away and back sends it again;
 *  - PGM Out Off, or a project without the two: nothing, ever.
 *
 * WHERE. As the unit's own notes: stock's send (FUN_08044A0E) with the two flags its notes use, so the two serial jacks
 * and, as USB Dev Out says, the computer's port (usbdev.c takes it from the same queue). MIDI Out's two Thru modes
 * (stock's default is one) silence the unit's notes and clock, not this: PGM Out is a switch of its own, and the queues are
 * the ones Thru puts its messages in, whole.
 * The USB-A jack needs one thing more: stock's packer for it (FUN_08044896) passes notes, clock, Start, Continue and Stop
 * and drops the rest, so its packet - the four bytes of a USB-MIDI Program Change - is put here in the ring that packer
 * fills, the way its caller does (FUN_08044AD8: the bytes, the length, a barrier, the index).
 *
 * WHOLE MESSAGES. Every output of stock's is a queue of whole messages, each with its status byte (no running status), and
 * SysEx never goes through them. The audio task (once a block) and the serial ports' interrupts empty them; the USB
 * host's interrupt empties the ring. Notes and clock are queued by the audio task, which can come between any two
 * instructions here: so the message is queued with interrupts off, about 100 instructions, and lands before or
 * after another, never inside.
 */
#include <stdint.h>
#include "midi/pgm.h"

#define FN(addr) ((addr) | 1u)
typedef void (*list_fn)(void *table, int param, const char *label, const char *const *names, int count, const char *xml);
typedef void (*num_fn)(void *table, int param, int type, const char *label, int min, int max, const char *xml);
typedef int (*get_fn)(const void *store, int param);
typedef void (*set_fn)(void *store, int param, int value);
typedef void (*send_fn)(void *midi, const uint8_t *msg, int jacks, int usb);
#define fw_register_list ((list_fn)FN(0x0808c0d8))
#define fw_register_num  ((num_fn)FN(0x0808c12c))
#define fw_get     ((get_fn)FN(0x08093e9c))          /* a store's value, 0 when it has none */
#define fw_set     ((set_fn)FN(0x08093ecc))          /* writes only an id that is there */
#define fw_add     ((set_fn)FN(0x08093ef6))
#define fw_row_add ((set_fn)FN(0x080a5038))          /* a page's row list: id, value */
#define fw_attr    ((void *(*)(void *, const char *))FN(0x0804a4c4))        /* FindAttribute(name) */
#define fw_qint    ((int (*)(void *, int32_t *))FN(0x0804a03c))             /* its number */
#define fw_tick    ((uint32_t (*)(void))FN(0x0807794c))                     /* ms */
#define fw_send    ((send_fn)FN(0x08044a0e))

#define APP      ((uint8_t *)0x24020088u)
#define EQ_STORE (APP + 0x1840u + 0x17b0u)           /* the open project's */
#define APP_CHANGED 0x8cc4u                          /* the project has changes */
#define ENG(o)   (*(const volatile uint8_t *)(0x2400a9c0u + (o)))
#define TO_JACKS 0xa68bu                             /* where notes go (FUN_0804D504) */
#define TO_USB   0xa68du
#define MIDI     ((uint8_t *)0x24002e88u)            /* stock's MIDI object */
#define RING(w)  (MIDI + 0x5c78u + ((w) & 3u) * 0x302u)      /* the USB-A jack's packets: 0x300 bytes, their length */
#define RING_W   (*(volatile uint32_t *)(MIDI + 0x6884u))
#define PGM_REST 200u                                /* ms */

struct pgm {                    /* J3 + J3_PGM, zeroed at boot */
    uint32_t tick;              /* when a row was last turned */
    uint16_t sent;              /* what went last: program | channel << 8; 0 = nothing since power-on */
    uint8_t hand;               /* a turn to send once the knob rests */
    uint8_t look;               /* pgm.h EQ_LOOK, the macros' too */
};
_Static_assert(sizeof(struct pgm) == J3_PGM_BYTES && __builtin_offsetof(struct pgm, look) == 7u, "struct pgm fills its J3 slot");

uint8_t *j3_block_b2(void);     /* padshape.c */

static const char xml_pgm[] = "pgmout", xml_ch[] = "pgmch";
/* Off, 1 .. 128: a number row has no word for 0 */
#define N10(a) a "0", a "1", a "2", a "3", a "4", a "5", a "6", a "7", a "8", a "9"
static const char *const names[129] = {
    "Off", "1", "2", "3", "4", "5", "6", "7", "8", "9", N10("1"), N10("2"), N10("3"), N10("4"), N10("5"), N10("6"),
    N10("7"), N10("8"), N10("9"), N10("10"), N10("11"), "120", "121", "122", "123", "124", "125", "126", "127", "128",
};

void pgm_register(void *table)
{
    fw_register_list(table, P_PGM, "PGM Out:", names, 129, xml_pgm);
    fw_register_num(table, P_PGMCH, 1, "PGM Ch:", 1, 16, xml_ch);
}

static int32_t clamp(int32_t v, int32_t lo, int32_t hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}

/* Tools MIDI as it stands with bank 2 (Global In first, Live Mode last): the two rows after it */
void pgm_rows(void *list)
{
    int ch = fw_get(EQ_STORE, P_PGMCH);
    fw_row_add(list, P_PGM, fw_get(EQ_STORE, P_PGM));
    fw_row_add(list, P_PGMCH, ch ? ch : 1);
}

static void put(uint8_t *store, int32_t pgm, int32_t ch)
{
    if (!fw_get(store, P_PGMCH)) {               /* neither is there (a channel is never 0) */
        fw_add(store, P_PGM, pgm);
        fw_add(store, P_PGMCH, ch);
        return;
    }
    fw_set(store, P_PGM, pgm);
    fw_set(store, P_PGMCH, ch);
}

void pgm_set(uint32_t id, int32_t value)
{
    uint8_t *j = j3_block_b2();
    int32_t pgm = fw_get(EQ_STORE, P_PGM), ch = fw_get(EQ_STORE, P_PGMCH);
    if (id == P_PGM)
        pgm = clamp(value, 0, 128);
    else
        ch = value;
    put(EQ_STORE, pgm, clamp(ch, 1, 16));
    APP[APP_CHANGED] = 1;
    if (j) {
        struct pgm *p = (struct pgm *)(j + J3_PGM);
        p->tick = fw_tick();
        p->hand = 1;
        p->look = 1;
    }
}

/* a number a file has, or 0. Disk task: the record was reset just before, so a file without the two leaves none */
static int32_t number(void *el, const char *name)
{
    int32_t v = 0;
    void *a = fw_attr(el, name);
    if (a)
        fw_qint(a, &v);
    return v;
}

void pgm_load(void *el, uint8_t *store)
{
    if (!el)
        return;
    int32_t pgm = clamp(number(el, xml_pgm), 0, 128), ch = clamp(number(el, xml_ch), 1, 16);
    if (pgm || ch != 1)
        put(store, pgm, ch);
}

static void send(uint32_t status, uint32_t program)
{
    const uint8_t msg[8] __attribute__((aligned(4))) = {(uint8_t)status, (uint8_t)program, 0, 0, 2};     /* stock's: 3 bytes, a spare one, how many count */
    uint32_t primask;
    __asm volatile("mrs %0, primask\n\tcpsid i" : "=r"(primask) : : "memory");
    int usb = ENG(TO_USB);
    fw_send(MIDI, msg, ENG(TO_JACKS), usb);
    if (usb) {
        uint32_t w = RING_W;
        uint8_t *packet = RING(w);
        packet[0] = 0x0c;                        /* cable 0, a Program Change */
        packet[1] = (uint8_t)status;
        packet[2] = (uint8_t)program;
        packet[3] = 0;
        *(uint16_t *)(packet + 0x300) = 4;
        __asm volatile("dmb" : : : "memory");
        RING_W = w + 1;
    }
    __asm volatile("msr primask, %0" : : "r"(primask) : "memory");
}

/* the open project's record has more than stock's entries */
void pgm_look(uint8_t *j)
{
    struct pgm *p = (struct pgm *)(j + J3_PGM);
    const uint16_t *e = *(const uint16_t *const *)(EQ_STORE + 4) + 4u * PGM_STOCK;
    uint32_t pgm = 0, ch = 1;
    for (unsigned n = PGM_COUNT - PGM_STOCK; n; n--, e += 4) {
        if (e[0] == P_PGM)
            pgm = e[2];
        else if (e[0] == P_PGMCH)
            ch = e[2];
    }
    if (!pgm) {
        p->hand = 0;
        return;
    }
    const uint32_t now = pgm | ch << 8;
    if (p->hand ? fw_tick() - p->tick < PGM_REST : now == p->sent)
        return;
    p->hand = 0;
    p->sent = (uint16_t)now;
    send(0xc0u | (ch - 1u), pgm - 1u);
}
