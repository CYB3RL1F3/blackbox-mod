/*
 * SCRIPT's reader, level 1: arrays, whose length is always known (2.13, script_plain.h). Their numbers follow the
 * variables in the instance. map, reduce .. are loops with the function's text as their body: nothing is called. Bank
 * 2, leaf code, disk task only.
 */
#include "scripts/script_plain.h"

#define NUMBERS_MAX 4096u /* in all arrays: 32 KB, so that no instance is bigger than level 2's */

/* The array an operand is; 0: only known while it runs. */
struct array *plain_array_of(unsigned operand)
{
    const union number_bits *const constant = operand >= PLAIN_CONSTANT ? plain_constant(operand) : 0;
    return constant && constant->half[1] == ARRAY_HIGH ? (struct array *)(void *)(reader->room + constant->half[0]) : 0;
}

/* How many numbers it has; 0: only known while it runs. */
uint32_t plain_array_length(unsigned operand)
{
    const struct array *const array = plain_array_of(operand);
    if (array)
        return array->length;
    if (operand == SC_POINTS)
        return reader->points;
    return operand == SC_SAMPLES ? SAMPLES_A_BLOCK : 0u;
}

/* The value is a new array. listed: its first numbers are written in the script. In a function or a loop it is made
   again each time, if anybody writes in it (plain_link). */
struct array *plain_new_array(uint32_t length, int is_listed)
{
    struct array *const array = plain->number_count + length > NUMBERS_MAX ? 0 : take_room(sizeof *array);
    if (!array) {
        plain_give_up();
        return &plain->spare_array;
    }
    array->before = plain->last_array;
    array->number = (uint16_t)plain->array_count++;
    array->first = (uint16_t)plain->number_count;
    array->length = (uint16_t)length;
    array->owner = plain->routine;
    array->is_remade = plain->routine || plain->loop.allowed;
    array->made_at = plain->count;
    if (is_listed && length)
        array->values = take_room(length * sizeof(union number_bits));
    plain->number_count += length;
    plain->last_array = array;
    if (array->is_remade)
        plain_emit(PLAIN_RESET, array->number, length >> 2, 0);
    plain_set(KIND_ARRAY, plain_array_constant(array), IS_CONSTANT);
    return array;
}

/* Somebody writes in the array that this operand is. */
void plain_array_written(unsigned operand)
{
    struct array *const array = plain_array_of(operand);
    if (array)
        array->is_written = 1;
    else
        plain->writes_unknown = 1;
    if (!array || !array->owner)
        plain_note_uses(SC_U_STATE);
    if (operand < SC_HOSTS) /* samples, points */
        plain_give_up();
}

/* ---- loops over one ---- */
/* From number `first` on; reads_items: each one into its place. */
NEVER_INLINE void plain_begin_turns(struct turns *turns, unsigned array, unsigned first, int reads_items)
{
    turns->index = (uint16_t)plain_new_place();
    turns->count = (uint16_t)plain_new_place();
    turns->item = (uint16_t)(reads_items ? plain_new_place() : 0u);
    plain_emit(PLAIN_MOV, turns->index, first, 0);
    plain_emit(PLAIN_LEN, turns->count, array, 0);
    turns->leaves = (uint16_t)plain_emit(PLAIN_JNLT, 0, turns->index, turns->count);
    turns->top = (uint16_t)plain->count;
    plain_start_label();
    if (reads_items)
        plain_emit(PLAIN_LDX, turns->item, array, turns->index);
}

/* The way back to the next number; behind it goes on what had no turns. */
NEVER_INLINE void plain_end_turns(const struct turns *turns)
{
    plain_start_label();
    plain_emit(PLAIN_LOOP, turns->top, turns->index, turns->count);
    plain_aim_here(turns->leaves);
}

/* ---- [1, 2, x] ---- */
/* How many values up to the ], after the [; back at the first one. */
static uint32_t count_values(void)
{
    const struct bookmark first = bookmark_here();
    uint32_t count = 0;
    while (reader->word.kind != ']' && reader->word.kind != T_END) {
        plain_skip_value();
        count++;
        if (!accept(','))
            break;
    }
    return_to(&first);
    return count;
}

/* The value goes to number `index`: now if it is known, or by an operation. */
static NEVER_INLINE void set_first_value(struct array *array, unsigned operand, uint32_t index, unsigned value)
{
    if (value < PLAIN_CONSTANT) {
        plain_emit(PLAIN_STX, value, operand, plain_number((double)index));
        array->is_filled_later = 1;
        return;
    }
    const union number_bits *const bits = plain_constant(value);
    array->values[2u * index] = bits->half[0];
    array->values[2u * index + 1u] = bits->half[1];
}

/* [a, b, c]: numbers, or lists of them. */
void plain_list(void)
{
    unsigned kind = KIND_ARRAY;
    next_word();
    const uint32_t count = count_values();
    struct array *const array = plain_new_array(count, 1);
    const unsigned operand = plain->value.place;
    for (uint32_t i = 0; i < count && !reader->failed; i++) {
        plain_assignment();
        if (!i && plain->value.kind == KIND_ARRAY)
            kind = KIND_ARRAYS;
        if (kind == KIND_ARRAYS && plain->value.kind != KIND_ARRAY)
            plain_give_up();
        const unsigned value = kind == KIND_ARRAYS ? plain->value.place : plain_use();
        if (reader->failed)
            return;
        set_first_value(array, operand, i, value);
        if (i + 1u < count || reader->word.kind == ',')
            expect(',');
    }
    expect(']');
    plain_set(kind, operand, IS_CONSTANT);
}

/* new Array(n), Array(n), after the word Array. */
void plain_array_of_length(void)
{
    expect('(');
    plain_assignment();
    expect(')');
    if (plain_is_array(plain->value.kind))
        return;
    const double length = plain_is_known(&plain->value) ? plain_known(plain->value.place) : -1.0;
    if (!(length >= 0 && length <= NUMBERS_MAX) || (double)(uint32_t)length != length)
        plain_give_up();
    else
        plain_new_array((uint32_t)length, 0);
}

/* ---- map, reduce, forEach, some, every ---- */
/* The function they are given is read as the loop's body. `result`: where what they give is. */
struct walk {
    struct turns turns;
    struct loop_state loop;
    struct callback_state callback;
    unsigned array, item_kind, first;
    unsigned method; /* W_* */
    unsigned result;
};

/* What there is before the first turn. The function is behind; what comes after it, reduce's second value, is read
   here. */
static NEVER_INLINE void before_turns(struct walk *walk)
{
    walk->first = CONSTANT_ZERO;
    walk->result = plain_new_place();
    plain_skip_value();
    if (walk->method == W_REDUCE) {
        if (accept(',')) {
            plain_assignment();
            plain_use();
        } else {
            walk->first = CONSTANT_ONE;
            plain_work_out(PLAIN_LDX, walk->array, CONSTANT_ZERO);
            plain->value.kind = (uint8_t)walk->item_kind;
            plain_use();
        }
        plain_move_into(walk->result);
    } else if (walk->method == W_MAP_) {
        const uint32_t length = plain_array_length(walk->array);
        if (!length)
            plain_give_up();
        plain_new_array(length, 0)->is_filled_later = 1;
        walk->result = plain->value.place;
    } else if (walk->method != W_FOREACH) {
        plain_emit(PLAIN_MOV, walk->result, walk->method == W_EVERY ? CONSTANT_ONE : CONSTANT_ZERO, 0);
    }
    accept(',');
    expect(')');
}

/* The names of what the function is given, (sum,) x, i, and the => after them. */
static NEVER_INLINE void name_parameters(const struct walk *walk)
{
    enum { SUM, ITEM, INDEX, PARAMETERS };

    const unsigned places[PARAMETERS] = {walk->result, walk->turns.item, walk->turns.index};
    const int has_brackets = accept(T_PARAMS);
    for (unsigned i = walk->method == W_REDUCE ? SUM : ITEM; reader->word.kind == T_NAME; i++) {
        if (i >= PARAMETERS) {
            plain_give_up();
            return;
        }
        const unsigned kind = i == ITEM ? walk->item_kind : KIND_NUMBER;
        struct symbol *const symbol = plain_add(plain_name_here(), kind, places[i]);
        symbol->flags = i == INDEX ? SYMBOL_THEIRS : 0;
        if (!has_brackets || !accept(','))
            break;
    }
    if (has_brackets)
        expect(')');
    expect(SIGN_ARROW);
}

/* The function's body: the value is what it gives. */
static NEVER_INLINE void callback_body(const struct walk *walk)
{
    if (reader->word.kind != '{') {
        plain_assignment();
        return;
    }
    plain_block();
    if (walk->method != W_FOREACH)
        plain_emit(PLAIN_MOV, plain->callback.result, CONSTANT_NAN, 0);
    plain_aim_here(plain->callback.returns);
    plain_set(KIND_NUMBER, plain->callback.result, IS_TEMPORARY);
}

/* What the method does with it -> the jump out of the loop, if it has found what it looks for. */
static NEVER_INLINE unsigned use_result(const struct walk *walk)
{
    const int is_every = walk->method == W_EVERY;
    switch (walk->method) {
    case W_FOREACH: return 0;
    case W_REDUCE:
        plain_use();
        plain_move_into(walk->result);
        return 0;
    case W_MAP_: plain_emit(PLAIN_STX, plain_use(), walk->result, walk->turns.index); return 0;
    }
    const unsigned goes_on = plain_jump_if(is_every);
    plain_emit(PLAIN_MOV, walk->result, is_every ? CONSTANT_ZERO : CONSTANT_ONE, 0);
    const unsigned leaves = plain_emit(PLAIN_JMP, 0, 0, 0);
    plain_aim_here(goes_on);
    return leaves;
}

/* map, filter, reduce, some ..: the function is written in the loop itself. */
static NEVER_INLINE void walk_array(unsigned method)
{
    struct walk walk;
    const struct symbol *const last = plain->last_symbol;
    expect('(');
    if (!is_function_here() || reader->word.known == W_FUNCTION || reader->word.known == W_ASYNC) {
        plain_give_up();
        return;
    }
    const struct bookmark function = bookmark_here();
    walk.method = method;
    plain_hold();
    walk.array = plain->value.place;
    walk.item_kind = plain->value.kind == KIND_ARRAYS ? KIND_ARRAY : KIND_NUMBER;
    before_turns(&walk);
    const struct bookmark end = bookmark_here();
    return_to(&function);
    plain_begin_turns(&walk.turns, walk.array, walk.first, 1);
    walk.loop = plain->loop;
    walk.callback = plain->callback;
    plain->loop = (struct loop_state){0, 0, LOOP_CALLBACK};
    plain->callback = (struct callback_state){(uint16_t)plain_new_place(), 0, 1};
    plain->blocks++;
    name_parameters(&walk);
    callback_body(&walk);
    const unsigned leaves = use_result(&walk);
    plain_end_turns(&walk.turns);
    plain_aim_here(leaves);
    plain_start_label();
    return_to(&end);
    plain_forget_names(last);
    plain->loop = walk.loop;
    plain->callback = walk.callback;
    plain->blocks--;
    if (method == W_MAP_)
        plain_set(KIND_ARRAY, walk.result, IS_CONSTANT);
    else
        plain_set(KIND_NUMBER, walk.result, IS_TEMPORARY);
}

/* ---- a.length, a.fill(x), a.map(..) ---- */
static void array_length(void)
{
    const uint32_t length = plain_array_length(plain->value.place);
    if (length)
        plain_set_number((double)length);
    else
        plain_work_out(PLAIN_LEN, plain->value.place, 0);
}

/* list.fill(x): a loop. */
static NEVER_INLINE void fill_array(void)
{
    struct turns turns;
    plain_push(0);
    expect('(');
    plain_assignment();
    expect(')');
    const unsigned filling = plain_use();
    struct plain_value *const array = plain_pop();
    plain_protect(array);
    plain_array_written(array->place);
    plain_begin_turns(&turns, array->place, CONSTANT_ZERO, 0);
    plain_emit(PLAIN_STX, filling, array->place, turns.index);
    plain_end_turns(&turns);
    plain->value = *array;
}

/* The value is an array: what comes after the point. */
void plain_array_member(uint32_t name)
{
    switch (name) {
    case W_LENGTH: array_length(); return;
    case W_FILL: fill_array(); return;
    case W_MAP_:
    case W_REDUCE:
    case W_FOREACH:
    case W_SOME:
    case W_EVERY: walk_array(name); return;
    }
    plain_give_up();
}
