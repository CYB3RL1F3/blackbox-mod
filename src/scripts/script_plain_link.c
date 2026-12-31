/*
 * SCRIPT's reader, level 1: the program made whole (2.13, script_plain.h): what each function reaches and how long it
 * can take, then the operands as script_op.h has them, and the tables behind the operations. Bank 2, leaf code, disk
 * task only.
 */
#include "scripts/script_plain.h"

/* ---- arrays nobody writes ---- */
/* They need not be made again each time: their RESET goes. */
struct removed {
    uint16_t *operations; /* the lowest first */
    uint32_t count;
};

/* How many of the operations before this one go: so far it moves down. */
static uint32_t count_before(const struct removed *removed, uint32_t operation)
{
    uint32_t low = 0, high = removed->count;
    while (low < high) {
        const uint32_t middle = (low + high) / 2u;
        if (removed->operations[middle] < operation)
            low = middle + 1u;
        else
            high = middle;
    }
    return low;
}

/* Somebody writes in this list, or may. */
static int is_written(const struct array *array)
{
    return array->is_written || plain->writes_unknown;
}

/* The RESETs that go. An array that its function returned without a copy may not be written: that is for level 2. */
static NEVER_INLINE void list_removed(struct removed *removed)
{
    removed->count = 0;
    for (const struct array *array = plain->last_array; array; array = array->before) {
        let_others_work(20);
        removed->count += array->is_remade && !is_written(array);
        if (array->is_given && !array->owner->makes_list && is_written(array))
            plain_give_up();
    }
    removed->operations = take_room(removed->count * 2u);
    uint32_t left = reader->failed ? 0 : removed->count;
    for (const struct array *array = plain->last_array; left; array = array->before)
        if (array->is_remade && !is_written(array))
            removed->operations[--left] = (uint16_t)array->made_at;
}

/* The operations move together over those that go, and the jumps with them. */
static NEVER_INLINE void remove_operations(const struct removed *removed)
{
    uint32_t gone = 0;
    for (uint32_t i = 0; i < plain->count; i++) {
        struct operation operation = plain->code[i];
        work_in_loop(i, 55);
        if (gone < removed->count && removed->operations[gone] == i) {
            gone++;
            continue;
        }
        if (plain_operands[operation.kind] & A_TO)
            operation.a = (uint16_t)(operation.a - count_before(removed, operation.a));
        plain->code[i - gone] = operation;
    }
    plain->count -= gone;
    reader->low -= gone * sizeof(struct operation);
    for (uint32_t i = 0; i < plain->routine_count; i++) {
        struct routine *const routine = &plain->routines[i];
        const uint32_t end = routine->start + routine->length;
        work_in_loop(i, 200);
        routine->start -= count_before(removed, routine->start);
        routine->length = end - count_before(removed, end) - routine->start;
    }
    for (struct line_chunk *chunk = plain->first_lines; chunk; chunk = chunk->after) {
        let_others_work(100u * chunk->count);
        for (uint32_t i = 0; i < chunk->count; i++)
            chunk->marks[i].operation -= (uint16_t)count_before(removed, chunk->marks[i].operation);
    }
}

/* ---- what a function reaches ---- */
/* Its steps, and with them what the functions it calls have -> 0; or the first of those that does not know its own
   yet. */
static NEVER_INLINE struct routine *add_up(struct routine *routine)
{
    const uint32_t end = routine->start + routine->length;
    uint32_t own = 0, most = 0, uses = routine->uses;
    int ends = 1;
    let_others_work(100);
    for (uint32_t i = routine->start; i < end; i++) {
        const struct operation *const operation = &plain->code[i];
        work_in_loop(i, 35);
        own += plain_steps[operation->kind];
        if (plain_operands[operation->kind] & TURN)
            ends = 0;
        if (operation->kind == PLAIN_RESET)
            most += operation->b;
        if (operation->kind == PLAIN_SKIP) /* a function inside it: not its own */
            i = operation->a - 1u;
        if (operation->kind != PLAIN_CALL)
            continue;
        struct routine *const called = &plain->routines[operation->a];
        if (called->state != ROUTINE_LINKED)
            return called;
        uses |= called->uses;
        ends = ends && called->most != NO_END;
        most += called->most;
    }
    most += own;
    routine->steps = (uint16_t)own;
    routine->most = ends && most < NO_END ? (uint16_t)most : NO_END;
    routine->uses = (uint16_t)uses;
    routine->state = ROUTINE_LINKED;
    if (own > 0xffffu)
        plain_give_up();
    return 0;
}

/* The functions it calls first; those that call each other in a circle are for level 2. */
static NEVER_INLINE void follow_calls(struct routine *routine)
{
    routine->caller = 0;
    while (routine && !reader->failed) {
        struct routine *const called = routine->state == ROUTINE_LINKED ? 0 : add_up(routine);
        if (!called) {
            routine = routine->caller;
            continue;
        }
        routine->state = ROUTINE_WAITS;
        if (called->state != ROUTINE_READ)
            plain_give_up();
        called->caller = routine;
        routine = called;
    }
}

/* ---- operands ---- */
/* The constants still in use get their numbers, one after the other: sums of constants left some behind -> how many. */
static NEVER_INLINE uint32_t number_constants(uint16_t *numbers)
{
    uint32_t count = 0;
    for (uint32_t i = 0; i < plain->count; i++) {
        const uint16_t *operand = &plain->code[i].a;
        work_in_loop(i, 50);
        for (unsigned read = plain_operands[plain->code[i].kind] >> 1 & 7u; read; read >>= 1, operand++)
            if (read & 1u && *operand >= PLAIN_CONSTANT)
                numbers[*operand - PLAIN_CONSTANT] = 1;
    }
    for (uint32_t i = 0; i < plain->constant_count; i++)
        if (numbers[i])
            numbers[i] = (uint16_t)++count;
    return count;
}

/* Where an operand is: bytes from v[]. The constants follow what the engine gives, the variables them. */
static uint16_t place_of(unsigned operand, const uint16_t *numbers, uint32_t constants)
{
    uint32_t place = operand;
    if (operand >= PLAIN_CONSTANT)
        place = SC_HOSTS + numbers[operand - PLAIN_CONSTANT] - 1u;
    else if (operand >= SC_HOSTS)
        place = operand + constants;
    return (uint16_t)(8u * place);
}

/* A loop's way back weighs what is between, itself too: in ones, or (the operation after it in the list) in
   sixteens. */
static NEVER_INLINE void weigh_loops(void)
{
    for (uint32_t i = 0; i < plain->count; i++) {
        struct operation *const back = &plain->code[i];
        work_in_loop(i, 10);
        if (!(plain_operands[back->kind] & TURN))
            continue;
        uint32_t steps = 0;
        for (uint32_t k = back->a; k <= i; k++) {
            steps += plain_steps[plain->code[k].kind];
            work_in_loop(k, 10);
        }
        if (steps > 255u) {
            back->kind++;
            steps = (steps + 15u) / 16u;
        }
        back->weight = (uint8_t)(steps > 255u ? 255u : steps);
    }
}

/* Every operand becomes a place in the instance, every jump and call a place in the program. */
static NEVER_INLINE void finish_operands(const uint16_t *numbers, uint32_t constants)
{
    for (uint32_t i = 0; i < plain->count; i++) {
        struct operation *const operation = &plain->code[i];
        const unsigned operands = plain_operands[operation->kind];
        unsigned places = (operands | (operands & A_SET) << 1) >> 1 & 7u; /* a, b, c: which are places */
        work_in_loop(i, 80);
        if (operation->kind == PLAIN_CALL) {
            const struct routine *const called = &plain->routines[operation->a];
            operation->a = (uint16_t)called->start;
            operation->b = called->steps;
        }
        if (operation->kind == PLAIN_SKIP)
            operation->kind = PLAIN_JMP;
        for (uint16_t *operand = &operation->a; places; places >>= 1, operand++)
            if (places & 1u)
                *operand = place_of(*operand, numbers, constants);
    }
}

/* ---- the tables ---- */
/* A constant's two words. An array's: how many numbers it has, how many may be written, where they are in bytes from
   v[]. */
static void copy_words(uint32_t *to, uint32_t low, uint32_t high, uint32_t arrays_at)
{
    if (high == ARRAY_HIGH) {
        const struct array *const array = (const struct array *)(const void *)(reader->room + low);
        low = array->length | (uint32_t)array->length << 16;
        high = 8u * (arrays_at + array->first);
    }
    to[0] = low;
    to[1] = high;
}

/* arrays_at: the place of the arrays' first number. */
static NEVER_INLINE void add_constants(struct sc_prog *program, const uint16_t *numbers, uint32_t arrays_at)
{
    uint32_t *const to = add_part(8u * program->constant_count);
    for (uint32_t i = 0; to && i < plain->constant_count; i++) {
        const union number_bits *const constant = plain_constant(PLAIN_CONSTANT + i);
        work_in_loop(i, 60);
        if (numbers[i])
            copy_words(to + 2u * (numbers[i] - 1u), constant->half[0], constant->half[1], arrays_at);
    }
}

/* The lists' records, then their first numbers. */
static NEVER_INLINE void add_arrays(struct sc_prog *program, uint32_t arrays_at)
{
    struct array_record *const records = add_part(program->record_count * (uint32_t)sizeof *records);
    uint32_t listed = 0;
    for (const struct array *array = plain->last_array; records && array; array = array->before) {
        records[array->number] = (struct array_record){
            array->first, array->length, array->values ? (uint16_t)listed : ALL_ZERO, 0};
        if (!array->values)
            continue;
        listed += array->length;
        uint32_t *const to = add_part(8u * array->length);
        for (uint32_t i = 0; to && i < array->length; i++) {
            copy_words(to + 2u * i, array->values[2u * i], array->values[2u * i + 1u], arrays_at);
            work_in_loop(i, 30);
        }
    }
    program->initial_count = listed;
}

/* The table of lines, out of the marks made while reading. */
static NEVER_INLINE void add_lines(struct sc_prog *program)
{
    const uint32_t room = (uint32_t)(reader->floor - reader->low);
    struct line_table table = {(uint8_t *)reader->low, 0, room, 0, 0, NO_FILE};
    for (const struct line_chunk *chunk = plain->first_lines; chunk; chunk = chunk->after) {
        let_others_work(120u * chunk->count);
        for (uint32_t i = 0; i < chunk->count; i++)
            note_line(&table, chunk->marks[i].operation, chunk->file, chunk->marks[i].line);
    }
    if (table.length + 2u > room) /* the last ones may be missing */
        refuse_room();
    reader->low += table.length;
    program->line_bytes = table.length;
}

/* The room is noise. */
static void clear_header(struct sc_prog *program)
{
    for (uint32_t *half = (uint32_t *)(void *)program; half < program->code; half++)
        *half = 0;
}

/* Level 1's program: what is not needed goes, places are given, loops get their weights, the tables go behind. */
void plain_link(const struct routine *main)
{
    struct sc_prog *const program = (struct sc_prog *)(void *)reader->room;
    struct removed removed;
    list_removed(&removed);
    if (!reader->failed)
        remove_operations(&removed);
    for (uint32_t i = 0; i < plain->routine_count && !reader->failed; i++)
        follow_calls(&plain->routines[i]);
    uint16_t *const numbers = take_room(2u * plain->constant_count);
    if (reader->failed)
        return;
    const uint32_t constants = number_constants(numbers), variables = plain->most_places - SC_HOSTS;
    const uint32_t arrays_at = SC_HOSTS + constants + variables;
    if (arrays_at > PLACES_IN_ALL) {
        plain_give_up();
        return;
    }
    weigh_loops();
    finish_operands(numbers, constants);
    clear_header(program);
    program->uses = main->uses;
    program->most = main->most == NO_END ? 0 : main->most;
    program->points = reader->points;
    program->level = 1;
    program->array = (uint8_t)plain_is_array(main->result_kind);
    program->entry = 8u * main->start;
    program->steps = main->steps;
    program->way_back = place_of(main->way_back, numbers, constants);
    program->result = place_of(main->result, numbers, constants);
    program->operation_count = plain->count;
    program->constant_count = constants;
    program->variable_count = variables;
    program->item_count = plain->number_count;
    program->record_count = plain->array_count;
    program->inst = sizeof(struct sc_inst) - 8u * SC_HOSTS + 8u * (arrays_at + plain->number_count);
    reader->floor = reader->high; /* what is above is still read */
    add_constants(program, numbers, arrays_at);
    add_arrays(program, arrays_at);
    add_lines(program);
    finish_program(program);
}
