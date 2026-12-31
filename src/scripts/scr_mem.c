/*
 * SCRIPT (2.13), the memory of the project's scripts: programs, instances, curves and the reader's room (scr_load.h).
 *
 * It is the firmware's heap (FUN_08044404 takes, FUN_08044470 gives back). The heap has no lock: it is used here as a
 * file command uses it, while wt_heap_in keeps the Wavetable's drawing off it. It grows down from the end of the
 * SDRAM and gets back only what is free below its lowest block. So a block of ours goes into the first hole it fits
 * in, with the same header in the same list, and stock's own function gives it back like any other. Without a hole it
 * goes below the lowest block, if that leaves ROOM_LEFT and what the Wavetable pads still wait for.
 *
 * What a script had is given back two audio blocks after scr_prog has begun to answer 0. A block of the audio task
 * that has read the pointers has ended by then. None of it goes while a job runs: a job may still read its program.
 */
#include "scripts/scr_load.h"
#include "core/j3.h"
#include "wavetable/wt.h"
#include "wavetable/wt_voice.h"

#define HEAP_LOWEST (*(volatile uint32_t *)0x24000088u)
#define PERMANENT_END (*(volatile uint32_t *)0x2400008cu)
#define HEAP_FIRST (*(struct heap_block *volatile *)0x24002e7cu)
#define HEAP_END 0xc4000000u
#define fw_heap_free ((void (*)(void *))FW_FUNCTION(0x08044470))
#define PAD_STORE(pad) (0x24020088u + 0x1840u + ((pad) >> 2) * 0xf0u + ((pad) & 3u) * 0x30u)

#define WORDS_A_STEP 8192u                 /* 8-byte words moved between two halts: 64 KB */

/* The heap's own header */
struct heap_block {
    struct heap_block *above, *below;
    uint32_t size;                         /* with this header */
    void *user;
};

/* Ours, between the heap's and the bytes */
struct held {
    struct held *next;                     /* while it is on its way back */
    uint32_t spare[3];
};
#define HEADERS (sizeof(struct heap_block) + sizeof(struct held))
#define WITH_HEADERS(bytes) ((((bytes) + 15u) & ~15u) + HEADERS)

uint8_t *j3_block_b2(void);

/* The heap's block of what scr_memory_take gave */
static struct heap_block *block_of(void *bytes)
{
    return (struct heap_block *)(void *)((uint8_t *)bytes - HEADERS);
}

/* What stock's allocators have left between them */
uint32_t scr_memory_free(void)
{
    const uint32_t lowest = HEAP_LOWEST, end = PERMANENT_END;
    return lowest > end ? lowest - end : 0u;
}

/* Where a block of `size` goes: into the first hole from the top, or below the lowest block if `left` bytes stay free
   there; 0: nowhere. `without`: a block of ours looked at as if it had gone. In the critical section */
static uint32_t find_place(uint32_t size, uint32_t left, const struct heap_block *without)
{
    uint32_t top = HEAP_END;
    for (struct heap_block *block = HEAP_FIRST; block; block = block->below) {
        if (block == without)
            continue;
        if (top - ((uint32_t)block + block->size) >= size)
            return top - size;
        top = (uint32_t)block;
    }
    const uint32_t end = PERMANENT_END;
    return top > end && top - end >= size + left ? top - size : 0u;
}

/* A block of the heap there, as stock's own function would have made it -> its bytes. In the critical section */
static void *put_block(uint32_t at, uint32_t size)
{
    struct heap_block *block = (struct heap_block *)at, *above = 0, *below = HEAP_FIRST;
    while (below && (uint32_t)below > at) {
        above = below;
        below = below->below;
    }
    struct held *held = (struct held *)(block + 1);
    block->above = above;
    block->below = below;
    block->size = size;
    block->user = held;
    if (above)
        above->below = block;
    else
        HEAP_FIRST = block;
    if (below)
        below->above = block;
    else
        HEAP_LOWEST = at;
    held->next = 0;
    return held + 1;
}

/* What the Wavetable pads have not got yet of their tables: wt_voice.c takes them a few frames after a project is
   there */
static uint32_t tables_to_come(void)
{
    const uint8_t *area = j3_block_b2() + J3_WT;
    const struct wt_cache *cache = (const struct wt_cache *)(const void *)(area + WTA_CACHE);
    uint32_t wanted = 0;
    for (uint32_t pad = 0; pad < 16u; pad++) {
        const int table = wt_pad_table((const uint8_t *)PAD_STORE(pad));
        if (table >= 0)
            wanted |= 1u << table;
    }
    int missing = 0;
    for (; wanted; wanted &= wanted - 1u)
        missing++;
    for (unsigned slot = 0; slot < WT_SLOTS; slot++)
        missing -= cache->base[slot] != 0;
    const uint32_t drawing = WT_WORK_FLOATS * sizeof(float) + sizeof(struct heap_block);
    return missing > 0 ? (uint32_t)missing * (WT_TABLE_BYTES + sizeof(struct heap_block)) + drawing : 0u;
}

/* The reader's room is asked for by this: no hole is counted */
uint32_t scr_memory_most(void)
{
    const uint32_t left = ROOM_LEFT + tables_to_come() + HEADERS, free = scr_memory_free();
    return free > left ? (free - left) & ~15u : 0u;
}

/* A block of the heap, for a program, an instance, a curve or the reader */
void *scr_memory_take(uint32_t bytes)
{
    const uint32_t size = WITH_HEADERS(bytes), left = ROOM_LEFT + tables_to_come();
    void *taken = 0;
    fw_critical_enter();
    const uint32_t at = find_place(size, left, 0);
    if (at)
        taken = put_block(at, size);
    fw_critical_leave();
    return taken;
}

/* Back to the heap. 0 is nothing to give */
void scr_memory_give(void *bytes)
{
    if (!bytes)
        return;
    fw_critical_enter();
    fw_heap_free(block_of(bytes) + 1);
    fw_critical_leave();
}

/* The program stands at the start of the reader's room: it gets a place of its own, the room goes back. The place is
   looked for as if the room had gone: a hole above it, or the room's own end, where it may lie across what it is a copy
   of, so it is moved from its end down. The room keeps everybody off until the copy is whole and in the list: stock
   takes nothing but what lies below the lowest block. `halt` is called on the way; what it answers but SC_OK is
   *result, and 0 comes back */
struct sc_prog *scr_memory_settle(void *room, int (*halt)(void *), void *context, int *result)
{
    struct heap_block *room_block = block_of(room);
    const uint32_t size = WITH_HEADERS(((const struct sc_prog *)room)->size);
    fw_critical_enter();
    const uint32_t at = find_place(size, 0, room_block);
    fw_critical_leave();
    const uint64_t *from = room;
    volatile uint64_t *to = (volatile uint64_t *)(at + HEADERS);
    *result = SC_OK;
    for (uint32_t word = (size - HEADERS) / 8u; word--;) {
        to[word] = from[word];
        if (word && word % WORDS_A_STEP == 0)
            *result = halt(context);
        if (*result != SC_OK) {
            scr_memory_give(room);
            return 0;
        }
    }
    fw_critical_enter();
    fw_heap_free(room_block + 1);
    struct sc_prog *program = put_block(at, size);
    fw_critical_leave();
    return program;
}

/* What a script had, on the list of what goes back. The caller has the critical section and has taken away every way
   to it */
void scr_memory_leave(struct loader *loader, void *bytes)
{
    if (!bytes)
        return;
    struct held *held = (struct held *)bytes - 1;
    held->next = loader->leaving;
    loader->leaving = held;
    loader->leaving_since = AUDIO_BLOCKS;
}

/* Two boundaries between audio blocks have gone by: the audio task reads none of it any more */
int scr_memory_left(const struct loader *loader)
{
    return AUDIO_BLOCKS - loader->leaving_since >= 2u;
}

/* The list goes back to the heap, unless the GUI has just put more on it */
void scr_memory_collect(struct loader *loader)
{
    struct held *held = 0;
    fw_critical_enter();
    if (scr_memory_left(loader)) {
        held = loader->leaving;
        loader->leaving = 0;
    }
    fw_critical_leave();
    while (held) {
        struct held *next = held->next;
        scr_memory_give(held + 1);
        held = next;
    }
}
