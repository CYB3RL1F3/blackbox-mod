/*
 * Level 2's memory (2.13, script_machine.h). Bank 2, leaf code.
 *
 * A block is made at the end of the half in use: nothing is looked for. When it is full, collect() copies the blocks
 * that are still in use to the other half, those named by the stack and the variables first, then those named by the
 * ones copied. Its cost is what is copied, at most SC_HEAP bytes, and is taken from the run's budget; a script
 * that makes nothing never comes here.
 */
#include "scripts/script_machine.h"

/* The memory of an instance before its first line: one empty half. */
void clear_heap(struct machine *machine)
{
    const uint32_t start = (uint32_t)__builtin_offsetof(struct machine, globals)
                           + 8u * machine->program->variable_count;
    machine->half_start = machine->heap_free = start;
    machine->heap_end = machine->other_start = start + SC_HEAP;
}

/* How long a block is. */
static uint32_t block_bytes(const struct block *block)
{
    if ((block->kind_slots & 255u) == BLOCK_TEXT)
        return TEXT_BYTES(block->aux);
    return BLOCK_BYTES(slots_of(block));
}

/* A block a value names: copied, if it was not before -> where it is now. */
static uint32_t copy_block(struct machine *machine, uint32_t offset)
{
    struct block *const from = block_at(machine, offset);
    if (from->kind_slots == MOVED)
        return from->aux;
    const uint32_t to = machine->heap_free, bytes = block_bytes(from);
    const cell *source = (const cell *)(const void *)from;
    cell *target = (cell *)(void *)block_at(machine, to);
    machine->heap_free = to + bytes;
    for (uint32_t left = bytes; left; left -= 8u)
        *target++ = *source++;
    from->kind_slots = MOVED;
    from->aux = to;
    return to;
}

/* The blocks these values name go to the other half; the values name them there. */
static void copy_named(struct machine *machine, cell *cells, uint32_t count)
{
    for (; count; count--, cells++)
        if (tag_of(*cells) >= TAG_HEAP)
            *cells = tagged(tag_of(*cells), copy_block(machine, low_of(*cells)));
}

/* The half is full: what is in use moves to the other one. First what the stack, the variables and the machine name,
   then what is named in the blocks that moved. */
void collect(struct machine *machine)
{
    const uint32_t start = machine->other_start, count = machine->program->variable_count;
    machine->other_start = machine->half_start;
    machine->half_start = machine->heap_free = start;
    machine->heap_end = start + SC_HEAP;
    for (uint32_t i = machine->top; i < STACK_PLACES; i++) /* left by functions that have ended */
        machine->stack[i] = UNDEFINED;
    copy_named(machine, &machine->held.thrown, sizeof machine->held / sizeof(cell));
    copy_named(machine, machine->stack, machine->top);
    copy_named(machine, machine->globals, count);
    for (struct call *call = &machine->calls[1]; call <= machine->call; call++)
        copy_named(machine, &call->promise, 1);
    for (uint32_t at = start; at < machine->heap_free;) {
        struct block *const block = block_at(machine, at);
        at += block_bytes(block);
        if ((block->kind_slots & 255u) != BLOCK_TEXT)
            copy_named(machine, block->slot, slots_of(block));
    }
    const uint32_t cells = STACK_PLACES + count, bytes = machine->heap_free - start;
    count_quarters(machine, bytes / BYTES_MOVED + cells);
}

/* reserve(): the half is full -> 1: there is space after all. A run that has no step left because it had to clean
   again and again, with hardly anything to win, has its memory full: that is what it says. */
int out_of_memory(struct machine *machine, uint32_t bytes)
{
    const uint32_t hardly_any = SC_HEAP / 8u;
    if (machine->quarters < 0 && machine->quarters_later <= 0)
        return stop_run(machine, SC_E_LONG);
    collect(machine);
    const uint32_t space = machine->heap_end - machine->heap_free;
    const int is_late = machine->quarters < 0;
    if (space < bytes || (is_late && machine->quarters_later <= 0 && space < hardly_any))
        return stop_run(machine, SC_E_MEMORY);
    return !is_late || refill_quarters(machine);
}

/* A block of undefined values. Its space has been reserved. */
uint32_t new_block(struct machine *machine, uint32_t slots, uint32_t aux)
{
    const uint32_t offset = machine->heap_free;
    struct block *const block = block_at(machine, offset);
    machine->heap_free = offset + BLOCK_BYTES(slots);
    block->kind_slots = slots << 8 | BLOCK_VALUES;
    block->aux = aux;
    for (uint32_t i = 0; i < slots; i++)
        block->slot[i] = UNDEFINED;
    return offset;
}

/* .. as a value of that kind. */
cell new_values(struct machine *machine, uint32_t tag, uint32_t slots, uint32_t aux)
{
    return tagged(tag, new_block(machine, slots, aux));
}

/* What `owner` holds gets space for `slots` values at least: half as much again, so that growing by one is cheap. */
int grow_inside(struct machine *machine, const cell *owner, uint32_t slots)
{
    const uint32_t before = room_inside(machine, block_of(machine, *owner));
    uint32_t after = before + before / 2u + 4u;
    if (slots <= before)
        return 1;
    if (slots > SC_HEAP / sizeof(cell))
        return stop_run(machine, SC_E_MEMORY);
    if (after < slots || !before)
        after = slots;
    if (!reserve(machine, BLOCK_BYTES(after)) || !take_quarters(machine, after))
        return 0;
    struct block *const block = block_of(machine, *owner);
    const cell inside = new_values(machine, TAG_BLOCK, after, 0);
    const cell *const from = before ? inside_of(machine, block) : 0;
    cell *const to = block_of(machine, inside)->slot;
    for (uint32_t i = 0; i < before; i++)
        to[i] = from[i];
    block->slot[INSIDE] = inside;
    return 1;
}
